"""Record exact pytest IDs in the expected collection and in JUnit cases."""

import json
from pathlib import Path


def pytest_addoption(parser):
    parser.addoption("--scenario-collection")


def pytest_collection_finish(session):
    if output := session.config.getoption("--scenario-collection"):
        Path(output).write_text(
            json.dumps(
                {
                    "run_id": session.config.getini("junit_suite_name"),
                    "nodeids": [item.nodeid for item in session.items],
                }
            )
        )


def pytest_collection_modifyitems(items):
    for item in items:
        item.user_properties.append(("scenario_nodeid", item.nodeid))
