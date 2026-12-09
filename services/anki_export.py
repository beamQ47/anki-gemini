"""Збірка .apkg пакетів для Anki."""

import hashlib
import os
from typing import Any

import genanki

from anki_ids import (
    InvalidIdError,
    canonical_model_id,
    canonical_model_name,
    deck_anki_id,
    note_guid,
    sanitize_field_names,
)
from services.css import build_card_templates, merge_css
from services.style_media import (
    collect_style_media_paths,
    rewrite_style_media_urls_for_apkg,
)

DECK_PATH_SEPARATOR = "::"

JsonDict = dict[str, Any]
CardDict = dict[str, Any]


def remove_quietly(path: str) -> None:
    """Прибрати тимчасовий файл, не перериваючи відповідь."""
    try:
        os.remove(path)
    except OSError as error:
        print(f"[export-deck] не вдалося прибрати {path}: {error}")


def build_ancestor_decks(ancestors: list[tuple[str, str]]) -> list[genanki.Deck]:
    """Колоди-батьки для .apkg, від кореня вниз."""
    decks: list[genanki.Deck] = []
    for ancestor_uuid, title in ancestors or []:
        decks.append(genanki.Deck(deck_anki_id(ancestor_uuid), title))
    return decks


def anki_deck_path(title: str, ancestors: list[tuple[str, str]]) -> str:
    """'університет::математика::лекція1' — повна назва для Anki."""
    return DECK_PATH_SEPARATOR.join([name for _, name in ancestors] + [title])


def build_anki_deck(
    title: str,
    field_names: list[str],
    cards: list[CardDict],
    css: str = "",
    templates: list[JsonDict] | None = None,
    deck_uuid: str | None = None,
    ancestors: list[tuple[str, str]] | None = None,
    model: genanki.Model | None = None,
    style_name: str | None = None,
    front_html: str = "",
    back_html: str = "",
) -> genanki.Deck:
    """Збірка .apkg однієї колоди."""
    leaf_title = (title or "").strip() or "Моя колода"
    deck_name = anki_deck_path(leaf_title, ancestors or [])

    names = sanitize_field_names(field_names)
    if not names:
        raise ValueError("Список імен полів порожній")

    try:
        deck_id = deck_anki_id(deck_uuid or deck_name)
    except InvalidIdError:
        fallback = hashlib.sha256(deck_name.encode("utf-8")).hexdigest()
        deck_id = int(fallback[:15], 16)

    if model is not None:
        my_model = model
    else:
        apkg_css = rewrite_style_media_urls_for_apkg(css or "")
        apkg_templates = build_card_templates(
            names, front_html=front_html or "", back_html=back_html or ""
        )
        for tpl in apkg_templates:
            tpl["qfmt"] = rewrite_style_media_urls_for_apkg(tpl.get("qfmt") or "")
            tpl["afmt"] = rewrite_style_media_urls_for_apkg(tpl.get("afmt") or "")
        # Канонічна спільна модель: якщо є стиль або набір полів.
        model_id = canonical_model_id(
            names,
            style_name=style_name,
            css=css,
            front_html=front_html,
            back_html=back_html,
        )
        model_name = canonical_model_name(names, style_name=style_name, css=css)
        my_model = genanki.Model(
            model_id,
            model_name,
            fields=[{"name": name} for name in names],
            templates=apkg_templates,
            css=merge_css(apkg_css),
        )
        my_model.style_name = style_name or ""
        my_model.front_html = front_html or ""
        my_model.back_html = back_html or ""

    my_deck = genanki.Deck(deck_id, deck_name)

    for index, card in enumerate(cards):
        nested = card.get("values")
        source = nested if isinstance(nested, dict) else card
        values = [
            clean_field_value(source.get(name), is_first_field=(idx == 0))
            for idx, name in enumerate(names)
        ]
        note_id = card.get("id")
        if note_id is None:
            note_id = f"legacy:{index}:{names[0]}:{values[0]}"
        try:
            guid = build_note_guid(note_id)
        except InvalidIdError:
            guid = genanki.guid_for(deck_name, f"legacy:{index}:{names[0]}:{values[0]}")
        my_deck.add_note(
            genanki.Note(model=my_model, fields=values, guid=guid)
        )

    return my_deck


def build_note_guid(note_uuid: str) -> str:
    """GUID нотатки — це її власний UUID."""
    return note_guid(note_uuid)


def clean_field_value(raw: Any, is_first_field: bool = False) -> str:
    """Очищає значення поля від заглушок (—, -, немає, N/A)."""
    from services.json_repair import clean_field_value as _clean
    return _clean(raw, is_first_field)


def build_subtree_package(
    root_deck: genanki.Deck,
    root_ancestors: list[tuple[str, str]],
    subtree: list[Any],
    user_id: str | None = None,
) -> genanki.Package:
    """Пакет із колоди та всього її піддерева."""
    decks: dict[int, genanki.Deck] = {}
    chains: list[list[tuple[str, str]]] = [list(root_ancestors or [])]

    decks[root_deck.deck_id] = root_deck

    # Кеш моделей для піддерева за сигнатурою (fields, style_name, css, front_html, back_html)
    ModelCacheKey = tuple[tuple[str, ...], str, str, str, str]
    models_cache: dict[ModelCacheKey, genanki.Model] = {}
    if root_deck.notes and root_deck.notes[0].model:
        rm = root_deck.notes[0].model
        rf = tuple(f["name"] for f in getattr(rm, "fields", []))
        models_cache[(
            rf,
            (getattr(rm, "style_name", None) or "").strip().lower(),
            (rm.css or "").strip(),
            (getattr(rm, "front_html", None) or "").strip(),
            (getattr(rm, "back_html", None) or "").strip(),
        )] = rm

    for node in subtree or []:
        chain = node.normalized_chain()
        chains.append(chain)

        names = sanitize_field_names(node.field_names)
        if not names:
            continue

        node_css = node.css or ""
        node_style = getattr(node, "style_name", None) or ""
        node_front_html = getattr(node, "front_html", None) or ""
        node_back_html = getattr(node, "back_html", None) or ""
        sig_key: ModelCacheKey = (
            tuple(names),
            node_style.strip().lower(),
            node_css.strip(),
            node_front_html.strip(),
            node_back_html.strip(),
        )

        shared_model = models_cache.get(sig_key)
        if shared_model is None:
            apkg_node_css = rewrite_style_media_urls_for_apkg(node_css)
            apkg_node_templates = build_card_templates(
                names, front_html=node_front_html, back_html=node_back_html
            )
            for tpl in apkg_node_templates:
                tpl["qfmt"] = rewrite_style_media_urls_for_apkg(tpl.get("qfmt") or "")
                tpl["afmt"] = rewrite_style_media_urls_for_apkg(tpl.get("afmt") or "")
            mid = canonical_model_id(
                names,
                style_name=node_style,
                css=node_css,
                front_html=node_front_html,
                back_html=node_back_html,
            )
            mname = canonical_model_name(names, style_name=node_style, css=node_css)
            shared_model = genanki.Model(
                mid,
                mname,
                fields=[{"name": name} for name in names],
                templates=apkg_node_templates,
                css=merge_css(apkg_node_css),
            )
            shared_model.style_name = node_style
            shared_model.front_html = node_front_html
            shared_model.back_html = node_back_html
            models_cache[sig_key] = shared_model

        try:
            child = build_anki_deck(
                title=node.title,
                field_names=node.field_names,
                cards=[{"id": c.id, "values": c.values} for c in node.cards or []],
                css=node.css,
                templates=node.templates,
                deck_uuid=node.normalized_uuid(),
                ancestors=chain,
                model=shared_model,
                style_name=node_style,
                front_html=node_front_html,
                back_html=node_back_html,
            )
        except ValueError:
            continue
        decks.setdefault(child.deck_id, child)

    for chain in chains:
        for ancestor_uuid, title in chain:
            ancestor_id = deck_anki_id(ancestor_uuid)
            if ancestor_id not in decks:
                decks[ancestor_id] = genanki.Deck(ancestor_id, title)

    pkg = genanki.Package(list(decks.values()))
    media_paths: list[str] = []
    seen_media: set[str] = set()
    subtree_templates: list[dict[str, Any]] = []
    for n in subtree or []:
        for tpl in n.templates or []:
            if isinstance(tpl, dict):
                subtree_templates.append(tpl)
        if n.front_html or n.back_html:
            subtree_templates.append({"qfmt": n.front_html or "", "afmt": n.back_html or ""})

    for p in collect_style_media_paths(
        css="\n".join((n.css or "") for n in subtree or []),
        templates=subtree_templates,
        user_id=user_id,
    ):
        if p not in seen_media:
            seen_media.add(p)
            media_paths.append(p)
    if media_paths:
        pkg.media_files = media_paths
    return pkg
