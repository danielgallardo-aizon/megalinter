#!/usr/bin/env python3
"""
Unit tests for the active linters missing in the flavor of the image

"""

import os
import unittest
import uuid
from types import SimpleNamespace
from unittest.mock import patch

from megalinter import config, flavor_factory, utilstest

FLAVOR = "test_flavor"
FLAVOR_LINTERS = ["JSON_PRETTIER"]


class flavor_missing_linters_test(unittest.TestCase):
    def setUp(self):
        flavors = {
            FLAVOR: {"label": "Test", "linters": FLAVOR_LINTERS},
            "CUSTOM": {"label": "Custom flavor", "linters": FLAVOR_LINTERS},
        }
        flavors_cache = patch.object(flavor_factory, "ALL_FLAVORS_CACHE", flavors)
        flavors_cache.start()
        self.addCleanup(flavors_cache.stop)

    def call_prerun(self, env_vars, flavor=FLAVOR):
        config.delete()
        request_id = str(uuid.uuid1())
        utilstest.linter_test_setup(
            {
                "request_id": request_id,
                "sub_lint_root": f"{os.path.sep}.automation{os.path.sep}test{os.path.sep}sample_project",
            }
        )
        with patch.object(flavor_factory, "get_image_flavor", return_value=flavor):
            mega_linter, _ = utilstest.call_mega_linter(
                {
                    "MEGALINTER_PRERUN": "true",
                    "MULTI_STATUS": "false",
                    "request_id": request_id,
                    **env_vars,
                }
            )
        return mega_linter

    def check_flavor(self, linter, fail_if_missing):
        request_id = str(uuid.uuid1())
        config.set_config(
            request_id, {"FAIL_IF_MISSING_LINTER_IN_FLAVOR": fail_if_missing}
        )
        self.addCleanup(config.delete, request_id)
        with patch.object(flavor_factory, "get_image_flavor", return_value=FLAVOR):
            return flavor_factory.check_active_linters_match_flavor(
                [linter], request_id
            )

    def test_missing_linter_stops_the_run(self):
        for flavor in (FLAVOR, "CUSTOM"):
            for suggestions in ("true", "false"):
                for activation in (
                    {"ENABLE_LINTERS": "JSON_PRETTIER,JAVASCRIPT_ES"},
                    {"ENABLE": "JAVASCRIPT"},
                ):
                    with self.subTest(
                        flavor=flavor, suggestions=suggestions, activation=activation
                    ):
                        with self.assertRaises(SystemExit) as error:
                            self.call_prerun(
                                {
                                    "FAIL_IF_MISSING_LINTER_IN_FLAVOR": "true",
                                    "FLAVOR_SUGGESTIONS": suggestions,
                                    **activation,
                                },
                                flavor,
                            )
                        self.assertEqual(84, error.exception.code)

    def test_flavor_with_every_linter_does_not_stop_the_run(self):
        mega_linter = self.call_prerun(
            {
                "ENABLE_LINTERS": "JSON_PRETTIER",
                "FAIL_IF_MISSING_LINTER_IN_FLAVOR": "true",
                "FLAVOR_SUGGESTIONS": "false",
            }
        )
        self.assertEqual(
            ["JSON_PRETTIER"], [linter.name for linter in mega_linter.active_linters]
        )

    def test_missing_linter_is_ignored_without_fail_nor_suggestions(self):
        for env_vars in ({}, {"FAIL_IF_MISSING_LINTER_IN_FLAVOR": "false"}):
            with self.subTest(env_vars), patch("logging.warning") as warning:
                mega_linter = self.call_prerun(
                    {
                        "ENABLE_LINTERS": "JSON_PRETTIER,JAVASCRIPT_ES",
                        "FLAVOR_SUGGESTIONS": "false",
                        **env_vars,
                    }
                )
                self.assertEqual(
                    ["JSON_PRETTIER"], [linter.name for linter in mega_linter.linters]
                )
                warnings = "\n".join(str(call.args[0]) for call in warning.mock_calls)
                self.assertNotIn("doesn't contain linters", warnings)
                self.assertIn(
                    "available in this MegaLinter image: JAVASCRIPT_ES", warnings
                )

    def test_missing_linter_that_does_not_stop_the_run_is_reported(self):
        for missing_linter in ("SWIFT_SWIFTLINT", "REPOSITORY_DEVSKIM"):
            with self.subTest(missing_linter):
                mega_linter = self.call_prerun(
                    {
                        "ENABLE_LINTERS": f"JSON_PRETTIER,{missing_linter}",
                        "FAIL_IF_MISSING_LINTER_IN_FLAVOR": "true",
                        "FLAVOR_SUGGESTIONS": "false",
                    }
                )
                self.assertEqual(
                    ["JSON_PRETTIER"],
                    [linter.name for linter in mega_linter.active_linters],
                )
                tips = "\n".join(tip["message"] for tip in mega_linter.tips)
                self.assertIn(
                    f"available in this MegaLinter image: {missing_linter}.", tips
                )

    def test_images_without_flavor_do_not_stop_the_run(self):
        for flavor in ("all", "none"):
            with self.subTest(flavor):
                mega_linter = self.call_prerun(
                    {
                        "ENABLE_LINTERS": "JAVASCRIPT_ES",
                        "SINGLE_LINTER": "JAVASCRIPT_ES" if flavor == "none" else "",
                        "FAIL_IF_MISSING_LINTER_IN_FLAVOR": "true",
                        "FLAVOR_SUGGESTIONS": "false",
                    },
                    flavor,
                )
                self.assertEqual(
                    ["JAVASCRIPT_ES"],
                    [linter.name for linter in mega_linter.active_linters],
                )

    def test_plugin_is_not_a_missing_linter(self):
        plugin = SimpleNamespace(name="LANG_TOOL", is_plugin=True, is_active=True)
        self.assertTrue(self.check_flavor(plugin, "true"))
        self.assertTrue(plugin.is_active)

    def test_advice_names_the_variable_to_change(self):
        for fail_if_missing, variable, other_variable in (
            ("true", "FAIL_IF_MISSING_LINTER_IN_FLAVOR", "FLAVOR_SUGGESTIONS"),
            ("false", "FLAVOR_SUGGESTIONS", "FAIL_IF_MISSING_LINTER_IN_FLAVOR"),
        ):
            with self.subTest(fail_if_missing=fail_if_missing):
                linter = SimpleNamespace(
                    name="LANG_TOOL", is_plugin=False, is_active=True
                )
                with self.assertLogs(level="WARNING") as logs:
                    if fail_if_missing == "true":
                        with self.assertRaises(SystemExit):
                            self.check_flavor(linter, fail_if_missing)
                    else:
                        self.assertFalse(self.check_flavor(linter, fail_if_missing))
                self.assertIn(f"{variable} to false", logs.output[0])
                self.assertNotIn(other_variable, logs.output[0])


if __name__ == "__main__":
    unittest.main()
