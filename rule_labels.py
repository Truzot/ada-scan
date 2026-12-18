"""Shared plain-English labels for axe rule IDs - used by the HTML report
and the email generator so merchants never see raw rule names."""

RULE_LABELS = {
    "image-alt": "missing image alt text",
    "color-contrast": "color-contrast failures",
    "aria-hidden-focus": "focusable elements hidden from screen readers",
    "button-name": "unlabeled buttons",
    "link-name": "unlabeled links",
    "label": "form fields missing labels",
    "aria-input-field-name": "unnamed ARIA input fields",
    "list": "list structure violations",
    "aria-required-parent": "broken ARIA structure",
    "target-size": "undersized tap targets",
    "keyboard-trap": "keyboard focus traps",
    "frame-title": "iframes missing titles",
    "html-has-lang": "missing page language",
    "document-title": "missing page titles",
    "select-name": "unlabeled dropdowns",
    "video-caption": "videos missing captions",
    "aria-valid-attr-value": "invalid ARIA attributes",
}


def rule_label(rule_id: str) -> str:
    return RULE_LABELS.get(rule_id, rule_id.replace("-", " ").replace("_", " "))
