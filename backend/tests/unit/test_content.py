import pytest

from app.services.content import ContentNotFoundError, ContentService
from app.settings import Settings


def test_get_reads_frontmatter_and_falls_back_to_heading(settings: Settings) -> None:
    service = ContentService(settings.content_dir)
    doc = service.get("stages/chunk")
    assert doc.title == "Chunking" and doc.summary == "Split documents." and doc.meta["phase"] == 3
    assert service.get("home.md").title == "Welcome"


@pytest.mark.parametrize("path", ["../secrets", "stages/../../x", "", "missing", "/etc/passwd"])
def test_paths_outside_content_or_missing_are_rejected(settings: Settings, path: str) -> None:
    with pytest.raises(ContentNotFoundError):
        ContentService(settings.content_dir).get(path)


def test_list_returns_every_markdown_file(settings: Settings) -> None:
    paths = [entry.path for entry in ContentService(settings.content_dir).list()]
    assert paths == ["home", "stages/chunk"]


def test_every_real_component_has_a_learn_card() -> None:
    from app.registry import Stage, registry

    registry.discover()
    cards = Settings(_env_file=None).content_dir / "components"
    missing = [
        meta.id
        for meta in (cls.meta for cls in registry.all())
        if meta.stage is not Stage.DEMO and not (cards / f"{meta.id}.md").is_file()
    ]
    assert missing == []
