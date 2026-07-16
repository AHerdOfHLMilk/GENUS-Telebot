from app.bot.keyboards import main_menu_keyboard, sections_inline_keyboard
from app.bot.notifications import notify_admins_of_registration
from app.db.models import MemberStatus
from app.services import members as members_service


def handle_start(database_session, telegram_client, settings, telegram_user_id):
    existing_member = members_service.get_member_by_telegram_id(database_session, telegram_user_id)
    if existing_member is not None and existing_member.status == MemberStatus.ACTIVE:
        telegram_client.send_message(
            chat_id=telegram_user_id,
            text=f"Welcome back, {existing_member.full_name}!",
            reply_markup=main_menu_keyboard(settings.app_base_url),
        )
        return
    if existing_member is not None and existing_member.pending_action is None:
        telegram_client.send_message(
            chat_id=telegram_user_id,
            text="Your registration is awaiting admin approval.",
        )
        return
    members_service.start_registration(database_session, telegram_user_id)
    telegram_client.send_message(
        chat_id=telegram_user_id,
        text="Welcome to GENUS attendance! What is your full name?",
    )


def handle_full_name(database_session, telegram_client, member, message_text):
    members_service.save_registration_name(database_session, member, message_text.strip())
    section_groups = members_service.list_sections(database_session)
    telegram_client.send_message(
        chat_id=member.telegram_id,
        text="Which section are you in?",
        reply_markup=sections_inline_keyboard(section_groups),
    )


def handle_section_choice(database_session, telegram_client, member, section_group_id, callback_query_id):
    pending_action = members_service.read_pending_action(member)
    if pending_action is None or pending_action.get("kind") != "awaiting_section_choice":
        telegram_client.answer_callback_query(
            callback_query_id,
            text="You're already registered — ask an admin to change your section.",
        )
        return
    valid_section_ids = [section_group.id for section_group in members_service.list_sections(database_session)]
    if section_group_id not in valid_section_ids:
        telegram_client.answer_callback_query(callback_query_id, text="That section is no longer available.")
        return
    members_service.assign_registration_section(database_session, member, section_group_id)
    telegram_client.answer_callback_query(callback_query_id)
    telegram_client.send_message(
        chat_id=member.telegram_id,
        text="Thanks! An admin will approve your registration shortly.",
    )
    notify_admins_of_registration(database_session, telegram_client, member)
