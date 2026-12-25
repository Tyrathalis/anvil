"""Fixtures shared by the test modules."""

import pytest

from tests import _stored


# Module-scoped: some modules write to the network they are given.
@pytest.fixture(scope="module")
def net_and_batch():
    if not _stored.have_local:
        pytest.skip("local pilot data not present")
    return _stored.net_and_windows(6)


@pytest.fixture(scope="module")
def net_and_feat():
    if not _stored.have_local:
        pytest.skip("local pilot data not present")
    return _stored.load_net(), _stored.featurizer()
