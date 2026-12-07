import pytest
from fastapi.testclient import TestClient

from tests.saga.driver import Driver, FakeQuotes, Outbound


@pytest.fixture
def saga(client: TestClient, auth: dict[str, str]) -> Driver:
    """OS em diagnostico, com mecanico, pronta para pedir orcamento."""
    outbound, quotes = Outbound(), FakeQuotes()
    runtime = client.app.state.runtime  # type: ignore[attr-defined]
    runtime.__dict__.update(send=outbound, quotes=quotes)
    driver = Driver(client, auth, outbound, quotes)
    driver.open_order()
    return driver
