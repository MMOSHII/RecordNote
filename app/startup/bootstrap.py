from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

from app.core.config import RuntimeConfigService
from app.core.database import AuthDatabase
from app.services.model_registry_service import ModelRegistryService
from app.services.stt_provider_manager import STTProviderManager
from app.startup.dependency_checker import DependencyIssue, port_available, validate_startup_dependencies
from app.startup.diagnostics import StartupLogger, sanitize_environment_summary
from app.startup.env_validator import ensure_directories, ensure_env_file, required_directories, validate_writable
from app.startup.frontend_recovery import FrontendRecovery
from app.startup.frontend_validator import validate_frontend
from app.startup.model_detector import auto_register_models, detect_local_models


@dataclass
class StartupCommand:
    backend: bool
    frontend: bool
    dev_mode: bool
    host: str
    backend_port: int
    frontend_port: int


class BootstrapManager:
    def __init__(self, *, repo_root: Path, config_service: RuntimeConfigService, logger: StartupLogger):
        self.repo_root = repo_root
        self.config_service = config_service
        self.logger = logger

    def setup_environment(self) -> Dict[str, object]:
        self.logger.step("Preparing environment")
        env_path = ensure_env_file(self.repo_root, self.logger)
        settings = self.config_service.snapshot()
        paths = required_directories(settings, self.repo_root)
        ensure_directories(paths, self.logger)
        writable_errors = validate_writable(paths)
        for error in writable_errors:
            self.logger.error(error)
        return {
            "env_path": env_path,
            "settings": sanitize_environment_summary(
                {
                    "app_env": settings.app_env,
                    "base_dir": settings.base_dir,
                    "auth_db_path": settings.auth_db_path,
                    "llm_provider": settings.llm_provider,
                    "stt_active_provider": settings.stt_active_provider,
                    "log_file_path": settings.log_file_path,
                }
            ),
            "paths": [str(path) for path in paths],
            "writable_ok": not writable_errors,
            "writable_errors": writable_errors,
        }

    def validate_and_recover_frontend(self) -> bool:
        """Validate the frontend directory and attempt automatic recovery if needed.

        Returns True when the frontend is healthy (or was successfully recovered).
        A False return is non-blocking: startup continues in backend-only mode.
        """
        self.logger.step("Validating frontend directory")
        result = validate_frontend(self.repo_root)
        if not result.needs_recovery:
            self.logger.info("Frontend directory verified", path=str(result.path))
            return True

        recovery = FrontendRecovery(repo_root=self.repo_root, logger=self.logger)
        return recovery.recover(validation=result)

    def validate_dependencies(self, *, command: StartupCommand) -> List[DependencyIssue]:
        settings = self.config_service.snapshot()
        checks = validate_startup_dependencies(
            settings=settings,
            require_frontend=command.frontend,
            require_backend=command.backend,
        )
        for item in checks:
            if item.ok:
                self.logger.info("Dependency check passed", name=item.name, detail=item.message)
            else:
                payload = {"name": item.name, "detail": item.message}
                if item.fix:
                    payload["fix"] = item.fix
                if item.blocking:
                    self.logger.error("Dependency check failed", **payload)
                else:
                    self.logger.warning("Optional dependency missing", **payload)
        return checks

    def initialize_database(self) -> bool:
        settings = self.config_service.snapshot()
        self.logger.step("Initializing authentication database", path=settings.auth_db_path)
        try:
            asyncio.run(AuthDatabase(settings.auth_db_path).init())
            self.logger.success("Database ready")
            return True
        except Exception as exc:
            self.logger.error("Database initialization failed", error=str(exc))
            return False

    def detect_and_register_models(self, env_path: Path) -> Dict[str, object]:
        self.logger.step("Detecting local AI models")
        model_root = (self.repo_root / "models").resolve()
        discovered = detect_local_models(model_root)
        registered = auto_register_models(env_path=env_path, discovered=discovered)

        self.logger.info(
            "Model discovery summary",
            gguf=len(discovered["gguf"]),
            faster_whisper=len(discovered["faster_whisper"]),
            embeddings=len(discovered["embeddings"]),
            auto_registered=len(registered),
        )

        settings = self.config_service.snapshot()
        checks = ModelRegistryService().validate_local_models(settings)
        for check in checks:
            if check.get("ok"):
                self.logger.info("Model path valid", name=check.get("name"), path=check.get("path"))
            else:
                self.logger.warning("Model path missing", name=check.get("name"), path=check.get("path"), message=check.get("message"))

        return {
            "discovered": discovered,
            "registered": registered,
            "validations": checks,
        }

    def validate_providers(self) -> List[dict]:
        self.logger.step("Validating AI provider availability")
        try:
            manager = STTProviderManager(self.config_service)
            statuses = manager.health()
        except Exception as exc:
            self.logger.error("Provider validation failed", error=str(exc))
            return []
        for item in statuses:
            status = item.get("status")
            log_payload = {
                "provider": item.get("provider"),
                "status": status,
                "provider_message": item.get("message"),
                "is_local": item.get("is_local"),
            }
            if status == "healthy":
                self.logger.info("Provider healthy", **log_payload)
            elif status == "disabled":
                self.logger.warning("Provider disabled", **log_payload)
            else:
                self.logger.warning("Provider unhealthy", **log_payload)
        return statuses

    def validate_ports(self, command: StartupCommand) -> bool:
        ok = True
        if command.backend and not port_available(command.host, command.backend_port):
            self.logger.error(
                "Backend port already in use",
                host=command.host,
                port=command.backend_port,
                fix=f"Stop existing process or choose another port with --backend-port {command.backend_port + 1}",
            )
            ok = False
        if command.frontend and not port_available(command.host, command.frontend_port):
            self.logger.error(
                "Frontend port already in use",
                host=command.host,
                port=command.frontend_port,
                fix=f"Stop existing process or choose another port with --frontend-port {command.frontend_port + 1}",
            )
            ok = False
        return ok

    def startup_summary(self) -> dict:
        settings = self.config_service.snapshot()
        return sanitize_environment_summary(
            {
                "app_env": settings.app_env,
                "base_dir": settings.base_dir,
                "auth_db_path": settings.auth_db_path,
                "llm_provider": settings.llm_provider,
                "stt_active_provider": settings.stt_active_provider,
                "log_file_path": settings.log_file_path,
            }
        )
