"""HTML helpers shared by approval screens."""
from html import escape


def render_decision_form(
    *,
    action: str,
    csrf_field: str,
    csrf_value: str,
    comment_label: str,
    comment_maxlength: int | None,
    form_class: str | None = None,
    actions_class: str | None = None,
    approve_button_class: str | None = None,
    reject_button_class: str | None = None,
    confirm: bool = False,
) -> str:
    form_class_attr = (
        f' class="{escape(form_class, quote=True)}"' if form_class is not None else ''
    )
    confirm_attr = (
        ' onsubmit="return confirm(\'確定しますか？\')"' if confirm else ''
    )
    maxlength_attr = (
        f' maxlength="{comment_maxlength}"'
        if comment_maxlength is not None
        else ''
    )
    csrf_input = (
        f'<input type="hidden" name="{escape(csrf_field, quote=True)}" '
        f'value="{escape(csrf_value, quote=True)}">'
    )
    buttons = (
        f'<button{_class_attr(approve_button_class)} name="decision" '
        'value="APPROVED">承認</button>'
        f'<button{_class_attr(reject_button_class)} name="decision" '
        'value="REJECTED">却下</button>'
    )
    if actions_class is not None:
        buttons = f'<div class="{escape(actions_class, quote=True)}">{buttons}</div>'

    return (
        f'<form{form_class_attr} method="post" '
        f'action="{escape(action, quote=True)}"{confirm_attr}>'
        f'{csrf_input}<label>{escape(comment_label, quote=True)}'
        f'<textarea name="comment"{maxlength_attr}></textarea></label>'
        f'{buttons}</form>'
    )


def _class_attr(value: str | None) -> str:
    return f' class="{escape(value, quote=True)}"' if value is not None else ''
