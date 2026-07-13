def main_menu_keyboard(app_base_url):
    return {
        "keyboard": [
            [{"text": "📍 Check in", "request_location": True}],
            [{"text": "❌ Can't attend"}],
            [{"text": "📈 My stats"}],
            [{"text": "📊 Dashboard", "web_app": {"url": f"{app_base_url}/app"}}],
        ],
        "resize_keyboard": True,
        "is_persistent": True,
    }


def sections_inline_keyboard(section_groups):
    keyboard_rows = []
    for section_group in section_groups:
        keyboard_rows.append([
            {"text": section_group.name, "callback_data": f"regsection:{section_group.id}"}
        ])
    return {"inline_keyboard": keyboard_rows}


def session_choice_inline_keyboard(session_list, callback_prefix):
    keyboard_rows = []
    for rehearsal_session in session_list:
        button_text = f"{rehearsal_session.title} {rehearsal_session.session_date}"
        keyboard_rows.append([
            {"text": button_text, "callback_data": f"{callback_prefix}:{rehearsal_session.id}"}
        ])
    return {"inline_keyboard": keyboard_rows}


def vetting_inline_keyboard(attendance_id):
    return {
        "inline_keyboard": [[
            {"text": "✅ Approve", "callback_data": f"vetapprove:{attendance_id}"},
            {"text": "❌ Reject", "callback_data": f"vetreject:{attendance_id}"},
        ]]
    }
