import importlib.util
import os
import tempfile
import unittest
from contextlib import contextmanager
from unittest.mock import patch


SCRIPT_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "scripts",
    "check_readmes.py",
)

SPEC = importlib.util.spec_from_file_location("check_readmes", SCRIPT_PATH)
checker = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(checker)


@contextmanager
def temporary_repository():
    original_cwd = os.getcwd()

    with tempfile.TemporaryDirectory() as temp_dir:
        os.chdir(temp_dir)
        try:
            yield temp_dir
        finally:
            os.chdir(original_cwd)


class TestLineOf(unittest.TestCase):

    def test_first_line(self):
        self.assertEqual(checker.line_of("hello", 0), 1)

    def test_second_line(self):
        self.assertEqual(checker.line_of("first\nsecond", 6), 2)

    def test_third_line(self):
        self.assertEqual(checker.line_of("a\nb\nc", 4), 3)


class TestTranslationOf(unittest.TestCase):

    def test_hyphen_format(self):
        self.assertEqual(
            checker.translation_of(
                "pull-requests",
                "fa",
                ["README.pull-requests-fa.md"],
            ),
            "README.pull-requests-fa.md",
        )

    def test_dot_format(self):
        self.assertEqual(
            checker.translation_of(
                "pull-requests",
                "fa",
                ["README.pull-requests.fa.md"],
            ),
            "README.pull-requests.fa.md",
        )

    def test_generic_format(self):
        self.assertEqual(
            checker.translation_of(
                "pull-requests",
                "fa",
                ["README.pull-requests.md"],
            ),
            "README.pull-requests.md",
        )

    def test_missing_translation(self):
        self.assertIsNone(
            checker.translation_of("pull-requests", "fa", [])
        )


class TestCheckLinks(unittest.TestCase):

    def test_valid_relative_link(self):
        with temporary_repository():
            with open("target.md", "w", encoding="utf-8") as file:
                file.write("# Target")

            with open("README.md", "w", encoding="utf-8") as file:
                file.write("[Target](target.md)")

            with patch.object(checker, "errors", []), \
                 patch.object(
                     checker.glob, "glob",
                     return_value=["README.md"]
                 ):
                checker.check_links()
                self.assertEqual(checker.errors, [])

    def test_broken_relative_link(self):
        with temporary_repository():
            with open("README.md", "w", encoding="utf-8") as file:
                file.write("[Missing](missing.md)")

            with patch.object(checker, "errors", []), \
                 patch.object(
                     checker.glob, "glob",
                     return_value=["README.md"]
                 ):
                checker.check_links()
                self.assertEqual(len(checker.errors), 1)
                self.assertIn("broken link", checker.errors[0][2])

    def test_empty_link(self):
        with temporary_repository():
            with open("README.md", "w", encoding="utf-8") as file:
                file.write("[Empty]()")

            with patch.object(checker, "errors", []), \
                 patch.object(
                     checker.glob, "glob",
                     return_value=["README.md"]
                 ):
                checker.check_links()
                self.assertEqual(len(checker.errors), 1)
                self.assertIn("empty link", checker.errors[0][2])


    def run_link_check(self, files, glob_result=None):
        for name, content in files.items():
            os.makedirs(os.path.dirname(name) or ".", exist_ok=True)
            with open(name, "w", encoding="utf-8") as file:
                file.write(content)

        with patch.object(checker, "errors", []), \
             patch.object(
                 checker.glob, "glob",
                 return_value=glob_result or ["README.md"]
             ):
            checker.check_links()
            return list(checker.errors)

    def test_link_inside_code_block_is_ignored(self):
        with temporary_repository():
            errors = self.run_link_check(
                {"README.md": "```\n[Example](missing.md)\n```\n"}
            )
            self.assertEqual(errors, [])

    def test_line_number_after_code_block(self):
        with temporary_repository():
            errors = self.run_link_check(
                {"README.md": "```\ncode\n```\n[Missing](missing.md)\n"}
            )
            self.assertEqual(len(errors), 1)
            self.assertEqual(errors[0][1], 4)

    def test_external_link_is_ignored(self):
        with temporary_repository():
            errors = self.run_link_check(
                {"README.md": "[Site](https://example.com/page.md) "
                              "[Mail](mailto:someone@example.com)"}
            )
            self.assertEqual(errors, [])

    def test_anchor_only_link_is_ignored(self):
        with temporary_repository():
            errors = self.run_link_check({"README.md": "[Top](#top)"})
            self.assertEqual(errors, [])

    def test_link_with_anchor_to_existing_file(self):
        with temporary_repository():
            errors = self.run_link_check({
                "README.md": "[Target](target.md#section)",
                "target.md": "# Target",
            })
            self.assertEqual(errors, [])

    def test_repository_blob_link(self):
        with temporary_repository():
            errors = self.run_link_check({
                "README.md": (
                    f"[Good]({checker.REPO_BLOB}target.md) "
                    f"[Bad]({checker.REPO_BLOB}missing.md)"
                ),
                "target.md": "# Target",
            })
            self.assertEqual(len(errors), 1)
            self.assertIn("missing.md", errors[0][2])

    def test_html_image_link(self):
        with temporary_repository():
            errors = self.run_link_check(
                {"README.md": '<img src="assets/missing.png">'}
            )
            self.assertEqual(len(errors), 1)
            self.assertIn("broken link", errors[0][2])

    def test_link_relative_to_file_folder(self):
        with temporary_repository():
            errors = self.run_link_check(
                {
                    "assets/steps/README.foo.md": "![Shot](../img/shot.png)",
                    "assets/img/shot.png": "",
                },
                ["assets/steps/README.foo.md"],
            )
            self.assertEqual(errors, [])

    def test_node_modules_is_skipped(self):
        with temporary_repository():
            errors = self.run_link_check(
                {"node_modules/pkg/README.md": "[Missing](missing.md)"},
                ["node_modules/pkg/README.md"],
            )
            self.assertEqual(errors, [])


class TestCheckLanguageTables(unittest.TestCase):

    def run_table_check(self, files):
        with patch.object(checker, "errors", []), \
             patch.object(
                 checker.glob, "glob",
                 return_value=sorted(files)
             ), \
             patch.object(
                 checker, "read",
                 side_effect=lambda path: files[path]
             ):
            checker.check_language_tables()
            return list(checker.errors)

    def test_identical_language_tables(self):
        table = (
            '<table><tr><td>'
            '<a href="README.md">English</a>'
            '<a href="README.fa.md">Persian</a>'
            '</td></tr></table>'
        )

        files = {
            "README.md": table,
            "README.fa.md": table,
        }

        self.assertEqual(self.run_table_check(files), [])

    def test_missing_language_table(self):
        files = {
            "README.md": (
                '<table><tr><td>'
                '<a href="README.md">English</a>'
                '</td></tr></table>'
            ),
            "README.fa.md": "# Persian README",
        }

        errors = self.run_table_check(files)

        self.assertTrue(
            any(
                "language table is missing" in error[2]
                for error in errors
            )
        )

    def test_different_language_tables(self):
        table = (
            '<table><tr><td>'
            '<a href="README.md">English</a>'
            '</td></tr></table>'
        )

        files = {
            "README.md": table,
            "README.fa.md": table.replace("English", "Persian"),
        }

        errors = self.run_table_check(files)

        self.assertTrue(
            any(
                "language table differs" in error[2]
                for error in errors
            )
        )

    def test_missing_language_file_link(self):
        table = (
            '<table><tr><td>'
            '<a href="README.md">English</a>'
            '<a href="README.missing.md">Missing</a>'
            '</td></tr></table>'
        )

        files = {"README.md": table}
        errors = self.run_table_check(files)

        self.assertTrue(
            any(
                "links to missing file" in error[2]
                for error in errors
            )
        )


    def test_readme_missing_from_table(self):
        table = (
            '<table><tr><td>'
            '<a href="README.md">English</a>'
            '</td></tr></table>'
        )

        files = {
            "README.md": table,
            "README.fa.md": table,
        }
        errors = self.run_table_check(files)

        self.assertTrue(
            any(
                "does not link to README.fa.md" in error[2]
                for error in errors
            )
        )


class TestCheckStructure(unittest.TestCase):

    def create_repository(self, translated_files=None):
        os.makedirs("assets/steps", exist_ok=True)
        os.makedirs("assets/steps-fa", exist_ok=True)

        with open(
            "assets/steps/README.foo.md",
            "w",
            encoding="utf-8",
        ) as file:
            file.write("# English tutorial")

        with open("README.md", "w", encoding="utf-8") as file:
            file.write("English README")

        with open("README.fa.md", "w", encoding="utf-8") as file:
            file.write("Persian README")

        for name in translated_files or []:
            with open(
                os.path.join("assets/steps-fa", name),
                "w",
                encoding="utf-8",
            ) as file:
                file.write("# Persian tutorial")

    def test_valid_structure(self):
        with temporary_repository():
            self.create_repository(["README.foo-fa.md"])

            with patch.object(checker, "errors", []), \
                 patch.object(checker, "warnings", []):
                checker.check_structure()

                self.assertEqual(checker.errors, [])
                self.assertEqual(checker.warnings, [])

    def test_missing_translation_is_warning(self):
        with temporary_repository():
            self.create_repository()

            with patch.object(checker, "errors", []), \
                 patch.object(checker, "warnings", []):
                checker.check_structure()

                self.assertEqual(checker.errors, [])
                self.assertTrue(
                    any(
                        "is not translated yet" in item[2]
                        for item in checker.warnings
                    )
                )

    def test_missing_tutorial_folder(self):
        with temporary_repository():
            os.makedirs("assets/steps")

            with open(
                "assets/steps/README.foo.md",
                "w",
                encoding="utf-8",
            ) as file:
                file.write("# Tutorial")

            with open("README.md", "w", encoding="utf-8") as file:
                file.write("English README")

            with open("README.fa.md", "w", encoding="utf-8") as file:
                file.write("Persian README")

            with patch.object(checker, "errors", []), \
                 patch.object(checker, "warnings", []):
                checker.check_structure()

                self.assertTrue(
                    any(
                        "tutorial folder" in item[2]
                        for item in checker.errors
                    )
                )

    def test_untranslated_filename_is_error(self):
        with temporary_repository():
            self.create_repository(["README.bar-fa.md"])

            with patch.object(checker, "errors", []), \
                 patch.object(checker, "warnings", []):
                checker.check_structure()

                self.assertTrue(
                    any(
                        "not a translation" in item[2]
                        for item in checker.errors
                    )
                )


    def write(self, path, content):
        with open(path, "w", encoding="utf-8") as file:
            file.write(content)

    def run_structure_check(self):
        with patch.object(checker, "errors", []), \
             patch.object(checker, "warnings", []):
            checker.check_structure()
            return list(checker.errors)

    def test_readme_links_to_other_language_tutorial(self):
        with temporary_repository():
            self.create_repository(["README.foo-fa.md"])
            os.makedirs("assets/steps-de")
            self.write("assets/steps-de/README.foo-de.md", "# German")
            self.write("README.de.md", "German README")
            self.write(
                "README.fa.md",
                "intro\n[Foo](assets/steps-de/README.foo-de.md)\n",
            )

            errors = self.run_structure_check()

            self.assertEqual(len(errors), 1)
            self.assertEqual(errors[0][0], "README.fa.md")
            self.assertEqual(errors[0][1], 2)
            self.assertIn("another language", errors[0][2])

    def test_english_readme_links_to_translation(self):
        with temporary_repository():
            self.create_repository(["README.foo-fa.md"])
            self.write("README.md", "[Foo](assets/steps-fa/README.foo-fa.md)")

            errors = self.run_structure_check()

            self.assertTrue(
                any(
                    item[0] == "README.md" and "another language" in item[2]
                    for item in errors
                )
            )

    def test_own_and_english_tutorial_links_are_allowed(self):
        with temporary_repository():
            self.create_repository(["README.foo-fa.md"])
            self.write(
                "README.fa.md",
                "[A](assets/steps-fa/README.foo-fa.md) "
                "[B](assets/steps/README.foo.md)",
            )

            self.assertEqual(self.run_structure_check(), [])

    def test_tutorial_folder_without_readme(self):
        with temporary_repository():
            self.create_repository(["README.foo-fa.md"])
            os.makedirs("assets/steps-de")
            self.write("assets/steps-de/README.foo-de.md", "# German")

            errors = self.run_structure_check()

            self.assertTrue(
                any(
                    "README.de.md is missing" in item[2]
                    for item in errors
                )
            )


class TestMain(unittest.TestCase):

    def setUp(self):
        # main() changes into the repository root; put the folder back afterwards.
        self.addCleanup(os.chdir, os.getcwd())

    def run_main(self, errors, warnings, in_actions):
        output = []
        env = {"GITHUB_ACTIONS": "true"} if in_actions else {}
        with patch.object(checker, "check_links"), \
             patch.object(checker, "check_language_tables"), \
             patch.object(checker, "check_structure"), \
             patch.object(checker, "errors", errors), \
             patch.object(checker, "warnings", warnings), \
             patch.dict(os.environ, env, clear=False), \
             patch("builtins.print", side_effect=output.append):
            if not in_actions:
                os.environ.pop("GITHUB_ACTIONS", None)
            code = checker.main()
        return code, output

    def test_github_annotation_format(self):
        code, output = self.run_main(
            [("README.md", 3, "broken link: x.md")],
            [("assets/steps-fa", 1, "not translated yet")],
            in_actions=True,
        )

        self.assertEqual(code, 1)
        self.assertIn(
            "::warning file=assets/steps-fa,line=1::not translated yet",
            output,
        )
        self.assertIn("::error file=README.md,line=3::broken link: x.md", output)

    def test_plain_output_format(self):
        code, output = self.run_main(
            [("README.md", 3, "broken link: x.md")],
            [],
            in_actions=False,
        )

        self.assertEqual(code, 1)
        self.assertIn("README.md:3: error: broken link: x.md", output)

    def test_warnings_alone_pass(self):
        code, _ = self.run_main(
            [],
            [("assets/steps-fa", 1, "not translated yet")],
            in_actions=False,
        )

        self.assertEqual(code, 0)

    def test_main_success(self):
        with patch.object(checker, "check_links"), \
             patch.object(checker, "check_language_tables"), \
             patch.object(checker, "check_structure"), \
             patch.object(checker, "errors", []), \
             patch.object(checker, "warnings", []), \
             patch("builtins.print"):

            self.assertEqual(checker.main(), 0)

    def test_main_with_errors(self):
        with patch.object(checker, "check_links"), \
             patch.object(checker, "check_language_tables"), \
             patch.object(checker, "check_structure"), \
             patch.object(
                 checker,
                 "errors",
                 [("README.md", 1, "Test error")]
             ), \
             patch.object(checker, "warnings", []), \
             patch("builtins.print"):

            self.assertEqual(checker.main(), 1)


if __name__ == "__main__":
    unittest.main()
