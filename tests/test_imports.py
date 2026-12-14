from __future__ import annotations

import importlib
import inspect
import re


def test_core_modules_import_without_heavy_bertopic_worker() -> None:
    modules = [
        "app.main",
        "app.ui",
        "app.session_state",
        "app.modules.dashboard",
        "app.modules.data_input",
        "app.modules.llm_screening",
        "app.modules.human_review",
        "app.modules.bertopic_analysis",
        "app.modules.pdf_extraction",
        "app.modules.profile",
        "app.modules.project_list",
        "app.services.auth",
        "app.services.db",
        "app.services.llm",
        "app.services.projects",
        "app.services.storage",
        "app.services.screening",
        "app.services.human_review",
        "app.services.bertopic_service",
        "app.services.pdf_service",
    ]
    for module_name in modules:
        importlib.import_module(module_name)

def test_homepage_i18n_keys_are_defined() -> None:
    main = importlib.import_module("app.main")
    messages = importlib.import_module("app.i18n.messages").MESSAGES
    source = "\n".join(
        inspect.getsource(obj)
        for obj in [
            main._render_auth_topbar,
            main._render_product_tour_dialog,
            main._render_auth_home,
        ]
    )
    static_keys = set(re.findall(r"t\([\"'](homepage_[^\"']+)[\"']\)", source))
    dynamic_keys = set()
    dynamic_keys.update({f"homepage_workflow_{index}_title" for index in range(1, 6)})
    dynamic_keys.update({f"homepage_workflow_{index}_body" for index in range(1, 6)})
    dynamic_keys.update({f"homepage_feature_{index}_title" for index in range(1, 7)})
    dynamic_keys.update({f"homepage_feature_{index}_body" for index in range(1, 7)})
    dynamic_keys.update({f"homepage_use_case_{index}_title" for index in range(1, 4)})
    dynamic_keys.update({f"homepage_use_case_{index}_body" for index in range(1, 4)})

    required_keys = static_keys | dynamic_keys
    assert "homepage_view_tour" not in source
    assert "homepage_view_example" not in source
    assert "homepage_create_project" not in source
    assert "homepage_use_case_{index}_label" not in source
    for language in ["zh-CN", "en"]:
        missing = sorted(required_keys - set(messages[language]))
        assert missing == []
