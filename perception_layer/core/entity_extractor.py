from __future__ import annotations

import re
from pathlib import Path

from common.config import load_perception_layer_settings
from common.models import Entity, OrganizationalEvent


class EntityExtractor:
    EMAIL_RE = re.compile(r"[\w.\-+]+@[\w.\-]+\.\w+")
    PROJECT_RE = re.compile(r"\b[A-Z]{2,6}-\d{2,6}\b")
    MONEY_RE = re.compile(r"(?:\$|USD|CNY|RMB)\s?\d+(?:,\d{3})*(?:\.\d+)?")
    DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
    NAME_RE = re.compile(r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)+\b")
    ORG_SUFFIXES = {"corp", "inc", "ltd", "llc", "company", "group", "co"}

    def __init__(self):
        settings = load_perception_layer_settings()
        self.settings = settings
        self.custom_entities = self._load_custom_entities(Path(settings.custom_entities_path))
        self.en_nlp = None
        self.zh_nlp = None
        try:
            import spacy

            try:
                self.en_nlp = spacy.load(settings.spacy_en_model)
            except Exception:
                self.en_nlp = None
            try:
                self.zh_nlp = spacy.load(settings.spacy_zh_model)
            except Exception:
                self.zh_nlp = None
        except Exception:
            self.en_nlp = None
            self.zh_nlp = None

    def extract(self, event: OrganizationalEvent, language: str) -> list[Entity]:
        text = event.text_for_analysis()
        entities: list[Entity] = []
        derived_people: list[str] = []

        def add_entity(value: str, entity_type: str, confidence: float, source: str = "rule"):
            if not value:
                return
            value = str(value).strip()
            if not value:
                return
            entity_type = self._canonical_type(entity_type)
            if any(existing.text == value and existing.type == entity_type for existing in entities):
                return
            if entity_type == "DATE" and any(existing.text == value and existing.type == "MONEY" for existing in entities):
                return
            if entity_type == "MONEY":
                entities[:] = [existing for existing in entities if not (existing.text == value and existing.type == "DATE")]
            if entity_type == "PERSON" and source == "derived":
                normalized = self._normalize_text(value)
                if any(
                    existing.type == "PERSON"
                    and self._normalize_text(existing.text) == normalized
                    and existing.confidence >= confidence
                    for existing in entities
                ):
                    return
            start = text.find(value)
            end = start + len(value) if start >= 0 else None
            entities.append(
                Entity(
                    text=value,
                    type=entity_type,
                    start=start if start >= 0 else None,
                    end=end,
                    confidence=confidence,
                    source=source,
                )
            )

        nlp = self.zh_nlp if language == "zh" else self.en_nlp
        if nlp is not None:
            try:
                doc = nlp(text)
                label_map = {
                    "PERSON": "PERSON",
                    "ORG": "ORG",
                    "DATE": "DATE",
                    "MONEY": "MONEY",
                    "EMAIL": "EMAIL",
                    "PROJECT_CODE": "PROJECT_CODE",
                }
                for ent in doc.ents:
                    mapped = label_map.get(ent.label_)
                    if mapped:
                        add_entity(ent.text, mapped, 0.83, "spacy")
            except Exception:
                pass

        for email in self.EMAIL_RE.findall(text):
            add_entity(email, "EMAIL", 0.98, "regex")
            local_part = email.split("@")[0].replace(".", " ").replace("_", " ").strip()
            if len(local_part.split()) >= 2:
                derived_people.append(local_part.title())

        for project_code in self.PROJECT_RE.findall(text):
            add_entity(project_code, "PROJECT_CODE", 0.98, "regex")

        for money in self.MONEY_RE.findall(text):
            add_entity(money, "MONEY", 0.93, "regex")

        for date in self.DATE_RE.findall(text):
            add_entity(date, "DATE", 0.9, "regex")

        if event.actor:
            actor_name = event.actor.split("@")[0].replace(".", " ").replace("_", " ").title()
            add_entity(actor_name, "PERSON", 0.76, "actor")
        for participant in event.participants:
            participant_name = participant.split("@")[0].replace(".", " ").replace("_", " ").title()
            add_entity(participant_name, "PERSON", 0.76, "participant")

        for field_name in ("project", "company", "contact_name", "file_name", "subject", "task_name"):
            value = event.content.get(field_name, "")
            if not value:
                continue
            entity_type = "ORG" if field_name in {"company"} else "PROJECT_CODE" if field_name == "project" and "-" in str(value) else "DOCUMENT" if field_name == "file_name" else "TOPIC"
            if field_name == "contact_name":
                entity_type = "PERSON"
            add_entity(str(value), entity_type, 0.7, "field")

        for name in self.NAME_RE.findall(text):
            cleaned_tokens = [token.rstrip(".").lower() for token in name.split()]
            if any(token in self.ORG_SUFFIXES for token in cleaned_tokens):
                add_entity(name, "ORG", 0.72, "pattern")
            else:
                add_entity(name, "PERSON", 0.68, "pattern")

        for person_name in derived_people:
            add_entity(person_name, "PERSON", 0.72, "derived")

        for candidate, candidate_type in self.custom_entities:
            if candidate and candidate.lower() in text.lower():
                add_entity(candidate, candidate_type, 0.77, "custom_dictionary")

        entities.sort(key=lambda item: (item.start or 0, item.type, item.text))
        return entities

    def _load_custom_entities(self, path: Path) -> list[tuple[str, str]]:
        if not path.exists():
            return []
        try:
            entries: list[tuple[str, str]] = []
            for raw_line in path.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line:
                    continue
                if "\t" in line:
                    entity_text, raw_type = line.split("\t", 1)
                    entries.append((entity_text.strip(), self._canonical_type(raw_type.strip() or self._infer_custom_type(entity_text.strip()))))
                else:
                    entries.append((line, self._infer_custom_type(line)))
            return entries
        except OSError:
            return []

    def _infer_custom_type(self, text: str) -> str:
        return "PROJECT_CODE" if "-" in text else "ORG"

    def _canonical_type(self, entity_type: str) -> str: #支持自定义字典
        normalized = entity_type.strip().upper().replace("ORGANIZATION", "ORG")
        return {
            "PERSON": "PERSON",
            "ORG": "ORG",
            "DATE": "DATE",
            "MONEY": "MONEY",
            "PROJECT_CODE": "PROJECT_CODE",
            "EMAIL": "EMAIL",
        }.get(normalized, entity_type)

    def _normalize_text(self, value: str) -> str:
        return re.sub(r"\s+", " ", value.strip().lower())

    def backend_name(self) -> str:
        if self.en_nlp is not None or self.zh_nlp is not None:
            return "spacy+rules"
        return "rules"

    def runtime_status(self) -> dict:
        return {
            "component": "entity_extraction",
            "backend": self.backend_name(),
            "custom_entities_path": self.settings.custom_entities_path,
            "custom_entities_count": len(self.custom_entities),
            "en_model": self.settings.spacy_en_model,
            "en_ready": self.en_nlp is not None,
            "zh_model": self.settings.spacy_zh_model,
            "zh_ready": self.zh_nlp is not None,
        }
