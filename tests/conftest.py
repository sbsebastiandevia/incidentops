import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from src.adapters.inbound.api.app import create_app
from src.adapters.outbound.factory import create_repository
from src.application.services import IncidentService


@pytest.fixture
def repository():
    """Repositorio SQLite en memoria, nuevo en cada prueba."""
    return create_repository("sqlite:///:memory:")


@pytest.fixture
def service(repository) -> IncidentService:
    return IncidentService(repository)


@pytest.fixture
def client(service: IncidentService) -> TestClient:
    return TestClient(create_app(service))


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


@pytest.fixture
def cli_database_url(tmp_path, monkeypatch) -> str:
    """DATABASE_URL hacia un archivo temporal: la CLI y la prueba ven los mismos datos."""
    url = f"sqlite:///{(tmp_path / 'incidentops.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    return url
