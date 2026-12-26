"""Endpoint registry stubbed as unreachable for scheduler harnesses.

Harnesses point at fake model URLs no DB registers. An unregistered endpoint
fails an automation run, so this stub raises a lookup error instead: URL used
as given, no credentials. Import the autouse fixture into a test module (or
conftest); tests of the registry itself request `real_endpoint_registry`.
"""
import pytest

import src.models.endpoints as endpoints

REAL_RESOLVE_OWNER_REGISTERED_ENDPOINT = endpoints.resolve_owner_registered_endpoint


class EndpointRegistryUnavailable(LookupError):
    pass


def _registry_unavailable(*_args, **_kwargs):
    raise EndpointRegistryUnavailable("endpoint registry stubbed in tests")


@pytest.fixture(autouse=True)
def endpoint_registry_unavailable():
    # own patch context: an autouse `monkeypatch` would undo after later fixtures' own patchers
    with pytest.MonkeyPatch.context() as patcher:
        patcher.setattr(endpoints, "resolve_owner_registered_endpoint", _registry_unavailable)
        yield


@pytest.fixture
def real_endpoint_registry(endpoint_registry_unavailable):
    # own context too, undone before the stub's: `monkeypatch` would put the stub back for the next test
    with pytest.MonkeyPatch.context() as patcher:
        patcher.setattr(endpoints, "resolve_owner_registered_endpoint", REAL_RESOLVE_OWNER_REGISTERED_ENDPOINT)
        yield
