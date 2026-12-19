"""Lifecycle manager for an isolated local Unity Catalog OSS server process."""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path
from types import TracebackType

import httpx

from uc_multi_engine.catalog.tokens import RsaJwtTokenIssuer, generate_rsa_private_key_pem


class LocalUCServerManager:
    """Starts and cleanly stops an isolated local Unity Catalog OSS server."""

    def __init__(
        self,
        uc_home: Path,
        work_dir: Path,
        port: int = 18080,
        enable_authorization: bool = True,
        java_home: Path | None = None,
    ) -> None:
        self._uc_home = uc_home.resolve()
        self._work_dir = work_dir.resolve()
        self._port = port
        self._enable_authorization = enable_authorization
        self._java_home = java_home
        self._process: subprocess.Popen[str] | None = None
        self._log_file_handle = None
        self._private_key_path = self._work_dir / "etc" / "conf" / "signing_key.pem"
        self._admin_token = ""

    @property
    def endpoint(self) -> str:
        """Return the HTTP base URL of the managed server."""
        return f"http://127.0.0.1:{self._port}"

    @property
    def admin_token(self) -> str:
        """Return the signed admin token for this server instance."""
        return self._admin_token

    @property
    def private_key_path(self) -> Path:
        """Return the path to the ephemeral RSA signing key."""
        return self._private_key_path

    def _prepare_work_dir(self) -> Path:
        conf_dir = self._work_dir / "etc" / "conf"
        db_dir = self._work_dir / "etc" / "db"
        logs_dir = self._work_dir / "etc" / "logs"
        conf_dir.mkdir(parents=True, exist_ok=True)
        db_dir.mkdir(parents=True, exist_ok=True)
        logs_dir.mkdir(parents=True, exist_ok=True)

        src_conf = self._uc_home / "etc" / "conf"
        for filename in ("hibernate.properties", "server.log4j2.properties"):
            src = src_conf / filename
            if src.exists():
                shutil.copy2(src, conf_dir / filename)

        generate_rsa_private_key_pem(self._private_key_path)
        auth_value = "enable" if self._enable_authorization else "disable"
        server_props = "\n".join(
            [
                "server.env=dev",
                f"server.authorization={auth_value}",
                f"server.token-signing-private-key-file={self._private_key_path}",
                "",
            ]
        )
        (conf_dir / "server.properties").write_text(server_props, encoding="utf-8")

        issuer = RsaJwtTokenIssuer(self._private_key_path)
        self._admin_token = issuer.issue_admin_token() if self._enable_authorization else ""

        classpath_file = self._uc_home / "server" / "target" / "classpath"
        if not classpath_file.exists():
            alt_cp = self._uc_home / "jars" / "classpath"
            if alt_cp.exists():
                classpath_file = alt_cp
            else:
                raise FileNotFoundError(
                    f"Unity Catalog classpath file not found under {self._uc_home}. "
                    "Build the server with './build/sbt server/package' first."
                )
        return classpath_file

    def start(self, startup_timeout_seconds: float = 45.0) -> None:
        """Boot the Unity Catalog OSS JVM process and block until ready."""
        classpath_file = self._prepare_work_dir()
        classpath = classpath_file.read_text(encoding="utf-8").strip()

        java_bin = "java"
        env = os.environ.copy()
        if self._java_home is not None:
            env["JAVA_HOME"] = str(self._java_home)
            env["PATH"] = f"{self._java_home / 'bin'}:{env.get('PATH', '')}"
            java_bin = str(self._java_home / "bin" / "java")

        db_file = self._work_dir / "etc" / "db" / "h2db.mv.db"
        if not db_file.exists():
            init_proc = subprocess.run(
                [
                    java_bin,
                    "-Dlog4j2.shutdownHookEnabled=false",
                    "-cp",
                    classpath,
                    "io.unitycatalog.server.UnityCatalogServer",
                    "--upgrade-schema",
                ],
                cwd=str(self._work_dir),
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            if init_proc.returncode != 0:
                raise RuntimeError(
                    f"Unity Catalog schema setup failed (code {init_proc.returncode}):\n"
                    f"{init_proc.stdout}\n{init_proc.stderr}"
                )

        log_path = self._work_dir / "etc" / "logs" / "uc-server.log"
        self._log_file_handle = log_path.open("w", encoding="utf-8")

        cmd = [
            java_bin,
            "-Dlog4j2.shutdownHookEnabled=false",
            "-cp",
            classpath,
            "io.unitycatalog.server.UnityCatalogServer",
            "-p",
            str(self._port),
        ]
        self._process = subprocess.Popen(
            cmd,
            cwd=str(self._work_dir),
            env=env,
            stdout=self._log_file_handle,
            stderr=subprocess.STDOUT,
            text=True,
        )

        deadline = time.monotonic() + startup_timeout_seconds
        headers = {"Authorization": f"Bearer {self._admin_token}"} if self._admin_token else {}
        while time.monotonic() < deadline:
            if self._process.poll() is not None:
                log_tail = log_path.read_text(encoding="utf-8")[-2000:]
                raise RuntimeError(
                    f"Unity Catalog OSS exited early (code {self._process.returncode}):\n{log_tail}"
                )
            try:
                resp = httpx.get(
                    f"{self.endpoint}/api/2.1/unity-catalog/catalogs",
                    headers=headers,
                    timeout=2.0,
                )
                if resp.status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.5)

        self.stop()
        raise TimeoutError(
            f"Unity Catalog OSS did not become ready on {self.endpoint} within "
            f"{startup_timeout_seconds}s"
        )

    def stop(self) -> None:
        """Terminate the managed Unity Catalog OSS server cleanly."""
        if self._process is not None and self._process.poll() is None:
            self._process.terminate()
            try:
                self._process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self._process.kill()
                self._process.wait(timeout=5)
        self._process = None
        if self._log_file_handle is not None:
            self._log_file_handle.close()
            self._log_file_handle = None

    def __enter__(self) -> LocalUCServerManager:
        self.start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self.stop()
