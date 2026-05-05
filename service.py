from sqlalchemy.orm import Session, aliased
from database import SessionLocal
from sqlalchemy import and_, or_
from typing import *
from loguru import logger
from fastapi import Request, UploadFile, HTTPException, status
from fastapi.responses import RedirectResponse, StreamingResponse
import models, schemas
import boto3
import jwt
from datetime import datetime, timezone, date, time
import requests
import math
import os
import json
import random
import asyncio
from pathlib import Path
from dotenv import load_dotenv
from agents import (
    Agent,
    Runner,
    RunConfig,
    ModelSettings,
    InputGuardrail,
    OutputGuardrail,
)
import agent_session_store as store


load_dotenv()


def convert_to_datetime(date_string):
    if date_string is None:
        return datetime.now()
    if not date_string.strip():
        return datetime.now()
    if "T" in date_string:
        try:
            return datetime.fromisoformat(date_string.replace("Z", "+00:00"))
        except ValueError:
            date_part = date_string.split("T")[0]
            try:
                return datetime.strptime(date_part, "%Y-%m-%d")
            except ValueError:
                return datetime.now()
    else:
        # Try to determine format based on first segment
        parts = date_string.split("-")
        if len(parts[0]) == 4:
            # Likely YYYY-MM-DD format
            try:
                return datetime.strptime(date_string, "%Y-%m-%d")
            except ValueError:
                return datetime.now()

        # Try DD-MM-YYYY format
        try:
            return datetime.strptime(date_string, "%d-%m-%Y")
        except ValueError:
            return datetime.now()

        # Fallback: try YYYY-MM-DD if not already tried
        if len(parts[0]) != 4:
            try:
                return datetime.strptime(date_string, "%Y-%m-%d")
            except ValueError:
                return datetime.now()

        return datetime.now()


class SessionStoreAdapter:

    def load_session(self, session_id: str) -> dict:
        return store.load_session_memory(session_id)

    def save_session(self, session_id: str, data: dict) -> None:
        store.save_session_memory(session_id, data)


_memory_adapter = SessionStoreAdapter()


async def agent_create_session(body: str):
    """Start a new chat session."""
    meta = store.create_session(title=body, session_id=body)
    return meta


async def agent_get_history(session_id: str):
    """Return the human-readable message history for a session."""
    if not store.get_session(session_id):
        raise HTTPException(404, "Session not found")
    messages = store.get_chat_history(session_id)
    return {"session_id": session_id, "messages": messages}


async def _agent_generate_title(
    first_message: str, run_config: RunConfig, agent: Agent
) -> str:
    """Ask the LLM for a short 4-word session title from the first user message."""
    try:
        result = await asyncio.wait_for(
            Runner.run(
                agent,
                f"Give a 4-word title (no quotes, no punctuation) that summarises this message: {first_message[:300]}",
                run_config=run_config,
            ),
            timeout=15,
        )
        title = str(result.final_output).strip()[:60]
        return title if title else first_message[:40]
    except Exception:
        return first_message[:40]


async def get_users(
    request: Request,
    db: Session,
):

    query = db.query(models.Users)

    users_all = query.all()
    users_all = (
        [new_data.to_dict() for new_data in users_all] if users_all else users_all
    )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"users_all": users_all},
    }
    return res


async def get_users_id(
    request: Request,
    db: Session,
    id: Union[int, float],
):

    query = db.query(models.Users)
    query = query.filter(and_(models.Users.id == id))

    users_one = query.first()

    users_one = (
        (users_one.to_dict() if hasattr(users_one, "to_dict") else vars(users_one))
        if users_one
        else users_one
    )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"users_one": users_one},
    }
    return res


async def post_users(
    request: Request,
    db: Session,
    raw_data: schemas.PostUsers,
):
    email: str = raw_data.email
    password: str = raw_data.password
    created_at: str = convert_to_datetime(raw_data.created_at)

    record_to_be_added = {
        "email": email,
        "password": password,
        "created_at": created_at,
    }
    new_users = models.Users(**record_to_be_added)
    db.add(new_users)
    db.commit()
    db.refresh(new_users)
    users_inserted_record = new_users.to_dict()

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"users_inserted_record": users_inserted_record},
    }
    return res


async def put_users_id(
    request: Request,
    db: Session,
    raw_data: schemas.PutUsersId,
):
    id: str = raw_data.id
    email: str = raw_data.email
    password: str = raw_data.password
    created_at: str = convert_to_datetime(raw_data.created_at)

    query = db.query(models.Users)
    query = query.filter(and_(models.Users.id == id))
    users_edited_record = query.first()

    if users_edited_record:
        for key, value in {
            "id": id,
            "email": email,
            "password": password,
            "created_at": created_at,
        }.items():
            setattr(users_edited_record, key, value)

        db.commit()

        db.refresh(users_edited_record)

        users_edited_record = (
            users_edited_record.to_dict()
            if hasattr(users_edited_record, "to_dict")
            else vars(users_edited_record)
        )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"users_edited_record": users_edited_record},
    }
    return res


async def delete_users_id(
    request: Request,
    db: Session,
    id: Union[int, float],
):

    query = db.query(models.Users)
    query = query.filter(and_(models.Users.id == id))

    record_to_delete = query.first()
    if record_to_delete:
        db.delete(record_to_delete)
        db.commit()
        users_deleted = record_to_delete.to_dict()
    else:
        users_deleted = record_to_delete

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"users_deleted": users_deleted},
    }
    return res


async def get_task_reminders(
    request: Request,
    db: Session,
):

    query = db.query(models.TaskReminders)

    task_reminders_all = query.all()
    task_reminders_all = (
        [new_data.to_dict() for new_data in task_reminders_all]
        if task_reminders_all
        else task_reminders_all
    )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"task_reminders_all": task_reminders_all},
    }
    return res


async def get_task_reminders_id(
    request: Request,
    db: Session,
    id: Union[int, float],
):

    query = db.query(models.TaskReminders)
    query = query.filter(and_(models.TaskReminders.id == id))

    task_reminders_one = query.first()

    task_reminders_one = (
        (
            task_reminders_one.to_dict()
            if hasattr(task_reminders_one, "to_dict")
            else vars(task_reminders_one)
        )
        if task_reminders_one
        else task_reminders_one
    )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"task_reminders_one": task_reminders_one},
    }
    return res


async def post_task_reminders(
    request: Request,
    db: Session,
    raw_data: schemas.PostTaskReminders,
):
    task_id: Union[int, float] = raw_data.task_id
    user_id: Union[int, float] = raw_data.user_id
    remind_at: str = convert_to_datetime(raw_data.remind_at)
    is_sent: Union[int, float] = raw_data.is_sent
    created_at: str = convert_to_datetime(raw_data.created_at)

    record_to_be_added = {
        "is_sent": is_sent,
        "task_id": task_id,
        "user_id": user_id,
        "remind_at": remind_at,
        "created_at": created_at,
    }
    new_task_reminders = models.TaskReminders(**record_to_be_added)
    db.add(new_task_reminders)
    db.commit()
    db.refresh(new_task_reminders)
    task_reminders_inserted_record = new_task_reminders.to_dict()

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"task_reminders_inserted_record": task_reminders_inserted_record},
    }
    return res


async def put_task_reminders_id(
    request: Request,
    db: Session,
    raw_data: schemas.PutTaskRemindersId,
):
    id: str = raw_data.id
    task_id: Union[int, float] = raw_data.task_id
    user_id: Union[int, float] = raw_data.user_id
    remind_at: str = convert_to_datetime(raw_data.remind_at)
    is_sent: Union[int, float] = raw_data.is_sent
    created_at: str = convert_to_datetime(raw_data.created_at)

    query = db.query(models.TaskReminders)
    query = query.filter(and_(models.TaskReminders.id == id))
    task_reminders_edited_record = query.first()

    if task_reminders_edited_record:
        for key, value in {
            "id": id,
            "is_sent": is_sent,
            "task_id": task_id,
            "user_id": user_id,
            "remind_at": remind_at,
            "created_at": created_at,
        }.items():
            setattr(task_reminders_edited_record, key, value)

        db.commit()

        db.refresh(task_reminders_edited_record)

        task_reminders_edited_record = (
            task_reminders_edited_record.to_dict()
            if hasattr(task_reminders_edited_record, "to_dict")
            else vars(task_reminders_edited_record)
        )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"task_reminders_edited_record": task_reminders_edited_record},
    }
    return res


async def delete_task_reminders_id(
    request: Request,
    db: Session,
    id: Union[int, float],
):

    query = db.query(models.TaskReminders)
    query = query.filter(and_(models.TaskReminders.id == id))

    record_to_delete = query.first()
    if record_to_delete:
        db.delete(record_to_delete)
        db.commit()
        task_reminders_deleted = record_to_delete.to_dict()
    else:
        task_reminders_deleted = record_to_delete

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"task_reminders_deleted": task_reminders_deleted},
    }
    return res


async def get_user_notification_preferences(
    request: Request,
    db: Session,
):

    query = db.query(models.UserNotificationPreferences)

    user_notification_preferences_all = query.all()
    user_notification_preferences_all = (
        [new_data.to_dict() for new_data in user_notification_preferences_all]
        if user_notification_preferences_all
        else user_notification_preferences_all
    )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {
            "user_notification_preferences_all": user_notification_preferences_all
        },
    }
    return res


async def get_user_notification_preferences_id(
    request: Request,
    db: Session,
    id: Union[int, float],
):

    query = db.query(models.UserNotificationPreferences)
    query = query.filter(and_(models.UserNotificationPreferences.id == id))

    user_notification_preferences_one = query.first()

    user_notification_preferences_one = (
        (
            user_notification_preferences_one.to_dict()
            if hasattr(user_notification_preferences_one, "to_dict")
            else vars(user_notification_preferences_one)
        )
        if user_notification_preferences_one
        else user_notification_preferences_one
    )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {
            "user_notification_preferences_one": user_notification_preferences_one
        },
    }
    return res


async def post_user_notification_preferences(
    request: Request,
    db: Session,
    raw_data: schemas.PostUserNotificationPreferences,
):
    user_id: Union[int, float] = raw_data.user_id
    in_app_enabled: Union[int, float] = raw_data.in_app_enabled
    browser_enabled: Union[int, float] = raw_data.browser_enabled
    reminder_offset_minutes: Union[int, float] = raw_data.reminder_offset_minutes
    updated_at: str = convert_to_datetime(raw_data.updated_at)

    record_to_be_added = {
        "user_id": user_id,
        "updated_at": updated_at,
        "in_app_enabled": in_app_enabled,
        "browser_enabled": browser_enabled,
        "reminder_offset_minutes": reminder_offset_minutes,
    }
    new_user_notification_preferences = models.UserNotificationPreferences(
        **record_to_be_added
    )
    db.add(new_user_notification_preferences)
    db.commit()
    db.refresh(new_user_notification_preferences)
    user_notification_preferences_inserted_record = (
        new_user_notification_preferences.to_dict()
    )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {
            "user_notification_preferences_inserted_record": user_notification_preferences_inserted_record
        },
    }
    return res


async def put_user_notification_preferences_id(
    request: Request,
    db: Session,
    raw_data: schemas.PutUserNotificationPreferencesId,
):
    id: str = raw_data.id
    user_id: Union[int, float] = raw_data.user_id
    in_app_enabled: Union[int, float] = raw_data.in_app_enabled
    browser_enabled: Union[int, float] = raw_data.browser_enabled
    reminder_offset_minutes: Union[int, float] = raw_data.reminder_offset_minutes
    updated_at: str = convert_to_datetime(raw_data.updated_at)

    query = db.query(models.UserNotificationPreferences)
    query = query.filter(and_(models.UserNotificationPreferences.id == id))
    user_notification_preferences_edited_record = query.first()

    if user_notification_preferences_edited_record:
        for key, value in {
            "id": id,
            "user_id": user_id,
            "updated_at": updated_at,
            "in_app_enabled": in_app_enabled,
            "browser_enabled": browser_enabled,
            "reminder_offset_minutes": reminder_offset_minutes,
        }.items():
            setattr(user_notification_preferences_edited_record, key, value)

        db.commit()

        db.refresh(user_notification_preferences_edited_record)

        user_notification_preferences_edited_record = (
            user_notification_preferences_edited_record.to_dict()
            if hasattr(user_notification_preferences_edited_record, "to_dict")
            else vars(user_notification_preferences_edited_record)
        )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {
            "user_notification_preferences_edited_record": user_notification_preferences_edited_record
        },
    }
    return res


async def get_tasks(
    request: Request,
    db: Session,
):

    query = db.query(models.Tasks)

    tasks_all = query.all()
    tasks_all = (
        [new_data.to_dict() for new_data in tasks_all] if tasks_all else tasks_all
    )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"tasks_all": tasks_all},
    }
    return res


async def get_tasks_id(
    request: Request,
    db: Session,
    id: Union[int, float],
):

    query = db.query(models.Tasks)
    query = query.filter(and_(models.Tasks.id == id))

    tasks_one = query.first()

    tasks_one = (
        (tasks_one.to_dict() if hasattr(tasks_one, "to_dict") else vars(tasks_one))
        if tasks_one
        else tasks_one
    )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"tasks_one": tasks_one},
    }
    return res


async def post_tasks(
    request: Request,
    db: Session,
    raw_data: schemas.PostTasks,
):
    user_id: Union[int, float] = raw_data.user_id
    list_id: Union[int, float] = raw_data.list_id
    title: str = raw_data.title
    description: str = raw_data.description
    priority: str = raw_data.priority
    status: str = raw_data.status
    due_date: str = convert_to_datetime(raw_data.due_date)
    completed_at: str = convert_to_datetime(raw_data.completed_at)
    created_at: str = convert_to_datetime(raw_data.created_at)

    record_to_be_added = {
        "title": title,
        "status": status,
        "list_id": list_id,
        "user_id": user_id,
        "due_date": due_date,
        "priority": priority,
        "created_at": created_at,
        "description": description,
        "completed_at": completed_at,
    }
    new_tasks = models.Tasks(**record_to_be_added)
    db.add(new_tasks)
    db.commit()
    db.refresh(new_tasks)
    tasks_inserted_record = new_tasks.to_dict()

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"tasks_inserted_record": tasks_inserted_record},
    }
    return res


async def put_tasks_id(
    request: Request,
    db: Session,
    raw_data: schemas.PutTasksId,
):
    id: str = raw_data.id
    user_id: Union[int, float] = raw_data.user_id
    list_id: Union[int, float] = raw_data.list_id
    title: str = raw_data.title
    description: str = raw_data.description
    priority: str = raw_data.priority
    status: str = raw_data.status
    due_date: str = convert_to_datetime(raw_data.due_date)
    completed_at: str = convert_to_datetime(raw_data.completed_at)
    created_at: str = convert_to_datetime(raw_data.created_at)

    query = db.query(models.Tasks)
    query = query.filter(and_(models.Tasks.id == id))
    tasks_edited_record = query.first()

    if tasks_edited_record:
        for key, value in {
            "id": id,
            "title": title,
            "status": status,
            "list_id": list_id,
            "user_id": user_id,
            "due_date": due_date,
            "priority": priority,
            "created_at": created_at,
            "description": description,
            "completed_at": completed_at,
        }.items():
            setattr(tasks_edited_record, key, value)

        db.commit()

        db.refresh(tasks_edited_record)

        tasks_edited_record = (
            tasks_edited_record.to_dict()
            if hasattr(tasks_edited_record, "to_dict")
            else vars(tasks_edited_record)
        )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"tasks_edited_record": tasks_edited_record},
    }
    return res


async def delete_tasks_id(
    request: Request,
    db: Session,
    id: Union[int, float],
):

    query = db.query(models.Tasks)
    query = query.filter(and_(models.Tasks.id == id))

    record_to_delete = query.first()
    if record_to_delete:
        db.delete(record_to_delete)
        db.commit()
        tasks_deleted = record_to_delete.to_dict()
    else:
        tasks_deleted = record_to_delete

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"tasks_deleted": tasks_deleted},
    }
    return res


async def delete_user_notification_preferences_id(
    request: Request,
    db: Session,
    id: Union[int, float],
):

    query = db.query(models.UserNotificationPreferences)
    query = query.filter(and_(models.UserNotificationPreferences.id == id))

    record_to_delete = query.first()
    if record_to_delete:
        db.delete(record_to_delete)
        db.commit()
        user_notification_preferences_deleted = record_to_delete.to_dict()
    else:
        user_notification_preferences_deleted = record_to_delete

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {
            "user_notification_preferences_deleted": user_notification_preferences_deleted
        },
    }
    return res


async def get_lists(
    request: Request,
    db: Session,
):

    query = db.query(models.Lists)

    lists_all = query.all()
    lists_all = (
        [new_data.to_dict() for new_data in lists_all] if lists_all else lists_all
    )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"lists_all": lists_all},
    }
    return res


async def get_lists_id(
    request: Request,
    db: Session,
    id: Union[int, float],
):

    query = db.query(models.Lists)
    query = query.filter(and_(models.Lists.id == id))

    lists_one = query.first()

    lists_one = (
        (lists_one.to_dict() if hasattr(lists_one, "to_dict") else vars(lists_one))
        if lists_one
        else lists_one
    )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"lists_one": lists_one},
    }
    return res


async def post_lists(
    request: Request,
    db: Session,
    raw_data: schemas.PostLists,
):
    user_id: Union[int, float] = raw_data.user_id
    name: str = raw_data.name
    color: str = raw_data.color
    created_at: str = convert_to_datetime(raw_data.created_at)

    record_to_be_added = {
        "name": name,
        "color": color,
        "user_id": user_id,
        "created_at": created_at,
    }
    new_lists = models.Lists(**record_to_be_added)
    db.add(new_lists)
    db.commit()
    db.refresh(new_lists)
    lists_inserted_record = new_lists.to_dict()

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"lists_inserted_record": lists_inserted_record},
    }
    return res


async def put_lists_id(
    request: Request,
    db: Session,
    raw_data: schemas.PutListsId,
):
    id: str = raw_data.id
    user_id: Union[int, float] = raw_data.user_id
    name: str = raw_data.name
    color: str = raw_data.color
    created_at: str = convert_to_datetime(raw_data.created_at)

    query = db.query(models.Lists)
    query = query.filter(and_(models.Lists.id == id))
    lists_edited_record = query.first()

    if lists_edited_record:
        for key, value in {
            "id": id,
            "name": name,
            "color": color,
            "user_id": user_id,
            "created_at": created_at,
        }.items():
            setattr(lists_edited_record, key, value)

        db.commit()

        db.refresh(lists_edited_record)

        lists_edited_record = (
            lists_edited_record.to_dict()
            if hasattr(lists_edited_record, "to_dict")
            else vars(lists_edited_record)
        )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"lists_edited_record": lists_edited_record},
    }
    return res


async def delete_lists_id(
    request: Request,
    db: Session,
    id: Union[int, float],
):

    query = db.query(models.Lists)
    query = query.filter(and_(models.Lists.id == id))

    record_to_delete = query.first()
    if record_to_delete:
        db.delete(record_to_delete)
        db.commit()
        lists_deleted = record_to_delete.to_dict()
    else:
        lists_deleted = record_to_delete

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"lists_deleted": lists_deleted},
    }
    return res


async def get_platform_auth_package_mayson_sso_auth_callback(
    request: Request,
    db: Session,
):

    user_identity: str = "i"

    user_password: str = "top_secret_area_51"

    from passlib.hash import md5_crypt

    encrypt_pass = md5_crypt.hash(user_password)

    # get user email from request

    try:
        param_obj = dict(request.query_params)

        not_found_page = "https://mayson.dev/not-found"
        user_identity = param_obj.get(
            "user_email", "no-user-identity-received-from-backend"
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, str(e))

    query = db.query(models.Users)
    query = query.filter(and_(models.Users.email == user_identity))
    has_a_record = query.count() > 0

    if has_a_record:
        pass

    else:

        record_to_be_added = {"email": user_identity, "password": encrypt_pass}
        new_users = models.Users(**record_to_be_added)
        db.add(new_users)
        db.commit()
        db.refresh(new_users)
        post_user_record = new_users.to_dict()

    query = db.query(models.Users)
    query = query.filter(and_(models.Users.email == user_identity))

    user_record = query.first()

    user_record = (
        (
            user_record.to_dict()
            if hasattr(user_record, "to_dict")
            else vars(user_record)
        )
        if user_record
        else user_record
    )

    import jwt
    from datetime import timezone

    secret_key = """ahfwM_52xboZLQqVgQxniK2oArbGE6BtmiuAuM1cCrQ="""
    bs_jwt_payload = {
        "exp": int(datetime.now(timezone.utc).timestamp() + 86400),
        "data": user_record,
    }

    generated_jwt = jwt.encode(bs_jwt_payload, secret_key, algorithm="HS256")

    # define client

    try:
        request_token = generated_jwt or "no-generated-jwt"
        request_provider = param_obj.get("provider", "no-provider-from-backend")
        final_url = f'{param_obj.get("frontend-redirect", not_found_page)}?token={request_token}&provider={request_provider}'

        return RedirectResponse(url=final_url)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, str(e))

    res = {
        "status": 200,
        "message": "The request has been successfully processed",
        "data": {"message": "success_response"},
    }
    return res


async def get_platform_auth_package_mayson_sso_auth_me(
    request: Request,
    db: Session,
):

    # get auth header

    try:
        auth_header = request.headers.get("authorization")
        auth_header = (
            auth_header[7:]
            if auth_header and auth_header.lower().startswith("bearer ")
            else auth_header
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, str(e))

    import jwt

    try:
        user_profile = jwt.decode(
            auth_header,
            """ahfwM_52xboZLQqVgQxniK2oArbGE6BtmiuAuM1cCrQ=""",
            algorithms=["HS256"],
        )
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token has expired.")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token.")

    # profile_data = user_profile["data"]

    try:
        profile_data = user_profile["data"]
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, str(e))

    res = {
        "status": 200,
        "message": "The request has been successfully processed",
        "data": {"user_profile": profile_data},
    }
    return res


async def post_platform_auth_package_mayson_auth_user_login(
    request: Request,
    db: Session,
    raw_data: schemas.PostPlatformAuthPackageMaysonAuthUserLogin,
):
    email: str = raw_data.email
    password: str = raw_data.password

    query = db.query(models.Users)
    query = query.filter(and_(models.Users.email == email))

    oneRecord = query.first()

    oneRecord = (
        (oneRecord.to_dict() if hasattr(oneRecord, "to_dict") else vars(oneRecord))
        if oneRecord
        else oneRecord
    )

    if oneRecord:
        from passlib.hash import md5_crypt

        password_hash_mayson = oneRecord["password"]
        password_valid = md5_crypt.verify(password, password_hash_mayson)
        if password_valid:
            validated_password = True
        else:
            validated_password = False
    else:
        validated_password = False

    login_status: str = "Login initiated"

    if validated_password:

        login_status = "Login success"

    else:

        raise HTTPException(status_code=401, detail="Bad credentials.")

    query = db.query(models.Users)
    query = query.filter(and_(models.Users.email == email))

    user_record = query.first()

    user_record = (
        (
            user_record.to_dict()
            if hasattr(user_record, "to_dict")
            else vars(user_record)
        )
        if user_record
        else user_record
    )

    import jwt
    from datetime import timezone

    secret_key = """ahfwM_52xboZLQqVgQxniK2oArbGE6BtmiuAuM1cCrQ="""
    bs_jwt_payload = {
        "exp": int(datetime.now(timezone.utc).timestamp() + 86400),
        "data": user_record,
    }

    generated_jwt = jwt.encode(bs_jwt_payload, secret_key, algorithm="HS256")

    login_status = "Login successful"

    res = {
        "status": 200,
        "message": "Login successful",
        "data": {"jwt": generated_jwt, "login_status": login_status},
    }
    return res


async def get_platform_auth_package_mayson_sso_auth_login_google(
    request: Request,
    db: Session,
):

    # define client

    try:
        import httpx

        async def google_login():
            async with httpx.AsyncClient() as client:
                headers = {
                    "Authorization": "Bearer v4.public.eyJlbWFpbF9pZCI6ICJzaGl2YW0uc3JpdmFzdGF2YSsxMDNAbm92b3N0YWNrLmNvbSIsICJ1c2VyX2lkIjogIjExZDU5MDRhMzM4NDQwODA5MzEyMTA1YjAxNTlhMDI0IiwgIm9yZ19pZCI6ICJOQSIsICJzdGF0ZSI6ICJzaWdudXAiLCAicm9sZV9uYW1lIjogIk5BIiwgInJvbGVfaWQiOiAiTkEiLCAicGxhbl9pZCI6ICIxMDEiLCAiYWNjb3VudF92ZXJpZmllZCI6ICIxIiwgImFjY291bnRfc3RhdHVzIjogIjEiLCAidXNlcl9uYW1lIjogInNoaXZhbTA5MzQ4Njk1ODc5NjUiLCAic2lnbnVwX3F1ZXN0aW9uIjogMCwgInRva2VuX2xpbWl0IjogbnVsbCwgInRva2VuX3R5cGUiOiAiYWNjZXNzIiwgImV4cCI6IDE3Nzg1ODMwMDgsICJleHBpcnlfdGltZSI6IDE3Nzg1ODMwMDh9TvY8U2NM7zFxJLpWXb7Fk1IikuuysIThvJpuX76mfXo5LiM5HRnLIe2Lj04KBSdiXje-rcXUaHU0EbNHw3X0Dg",
                    "Content-Type": "application/json",
                }

                res = await client.get(
                    "https://api-release.beemerbenzbentley.site/sigma/api/v1/sso/auth/google/login?collection_id=coll_972a72faabe64a418a54b4518fd994de",
                    headers=headers,
                )

            res.raise_for_status()

            try:
                response_obj = dict(res.json())
                final_url = response_obj.get("value")
                return final_url
            except Exception as e:
                return f"https://mayson.dev/not-found?reason={str(e)}"

        return RedirectResponse(url=await google_login())
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, str(e))

    res = {
        "status": 200,
        "message": "The request has been successfully processed",
        "data": {"message": "success_response"},
    }
    return res


async def post_platform_auth_package_mayson_auth_user_register(
    request: Request,
    db: Session,
    raw_data: schemas.PostPlatformAuthPackageMaysonAuthUserRegister,
):
    email: str = raw_data.email
    password: str = raw_data.password

    query = db.query(models.Users)
    query = query.filter(and_(models.Users.email == email))

    existing_record = query.first()

    existing_record = (
        (
            existing_record.to_dict()
            if hasattr(existing_record, "to_dict")
            else vars(existing_record)
        )
        if existing_record
        else existing_record
    )

    if existing_record:

        raise HTTPException(status_code=400, detail="User already exists.")
    else:
        pass

    from passlib.hash import md5_crypt

    encrypt_pass = md5_crypt.hash(password)

    record_to_be_added = {"email": email, "password": encrypt_pass}
    new_users = models.Users(**record_to_be_added)
    db.add(new_users)
    db.commit()
    db.refresh(new_users)
    post_user_record = new_users.to_dict()

    res = {"status": 200, "message": "User registered successfully", "data": {}}
    return res
