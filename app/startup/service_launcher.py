from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import List

from app.startup.diagnostics import StartupLogger


@dataclass
class LaunchOptions:
    backend: bool
    frontend: bool
    dev_mode: bool
    host: str
    backend_port: int
    frontend_port: int
    install_frontend_deps: bool = True


class ServiceLauncher:
    def __init__(self, repo_root: Path, logger: StartupLogger):
        self.repo_root = repo_root
        self.logger = logger
        self.processes: List[subprocess.Popen] = []

    def _start_backend(self, options: LaunchOptions) -> None:
        cmd = [
            sys.executable,
            "-m",
            "uvicorn",
            "main:app",
            "--host",
            options.host,
            "--port",
            str(options.backend_port),
        ]
        if options.dev_mode:
            cmd.append("--reload")
        process = subprocess.Popen(cmd, cwd=str(self.repo_root))
        self.processes.append(process)
        self.logger.success("Backend started", pid=process.pid, command=" ".join(cmd))

    def _start_frontend(self, options: LaunchOptions) -> None:
        frontend_dir = self.repo_root / "frontend"
        if not frontend_dir.exists():
            self.logger.warning("Frontend directory not found; skipping frontend startup")
            return

        if options.install_frontend_deps and not (frontend_dir / "node_modules").exists():
            self.logger.step("Installing frontend dependencies")
            install = subprocess.run(["npm", "install"], cwd=str(frontend_dir), check=False)
            if install.returncode != 0:
                raise RuntimeError("npm install failed in frontend/")

        cmd = ["npm", "run", "dev" if options.dev_mode else "preview", "--", "--host", options.host, "--port", str(options.frontend_port)]

        if not options.dev_mode:
            build = subprocess.run(["npm", "run", "build"], cwd=str(frontend_dir), check=False)
            if build.returncode != 0:
                raise RuntimeError("Frontend production build failed")

        process = subprocess.Popen(cmd, cwd=str(frontend_dir))
        self.processes.append(process)
        self.logger.success("Frontend started", pid=process.pid, command=" ".join(cmd))

    def _terminate_all(self) -> None:
        for proc in self.processes:
            if proc.poll() is None:
                proc.terminate()

        deadline = time.time() + 8
        while time.time() < deadline:
            if all(proc.poll() is not None for proc in self.processes):
                return
            time.sleep(0.2)

        for proc in self.processes:
            if proc.poll() is None:
                proc.kill()

    def run(self, options: LaunchOptions) -> int:
        if options.backend:
            self._start_backend(options)
        if options.frontend:
            self._start_frontend(options)

        if not self.processes:
            self.logger.error("No services selected to launch")
            return 2

        def _signal_handler(signum, _frame):
            self.logger.warning("Shutdown signal received", signal=signum)
            self._terminate_all()

        signal.signal(signal.SIGINT, _signal_handler)
        signal.signal(signal.SIGTERM, _signal_handler)

        try:
            while True:
                for proc in self.processes:
                    code = proc.poll()
                    if code is not None:
                        self.logger.warning("Child process exited", pid=proc.pid, exit_code=code)
                        self._terminate_all()
                        return code
                time.sleep(0.5)
        finally:
            self._terminate_all()
