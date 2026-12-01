"""Remind users to resume a paused task at most once per Beijing day."""

from sqlalchemy import or_, update

from .daily_schedule import local_now
from .models import Task


def dispatch_pause_reminders(app):
    from utils.notification import sendQQmessage, wx_send

    now = local_now()
    if now.hour < 9:
        return

    today = now.date().isoformat()
    pending = (
        Task.enabled.is_(True),
        Task.paused.is_(True),
        or_(Task.paused_reminder_on.is_(None), Task.paused_reminder_on < today),
    )
    session_factory = app.config["DB_SESSION_FACTORY"]
    with session_factory() as db:
        task_ids = [task_id for (task_id,) in db.query(Task.id).filter(*pending).all()]

    for task_id in task_ids:
        with session_factory() as db:
            task = db.get(Task, task_id)
            if task is None:
                continue
            wx_key = (task.wx_key or "").strip()
            qq_key = (task.qq_key or "").strip()
            if not (wx_key or qq_key):
                continue
            message = f"{task.name} 的签到任务（#{task.id}）仍处于暂停状态，记得在管理后台点击「恢复签到」。"
            # Claim the day before delivery. After an uncertain provider response, retrying
            # or switching channels could send a duplicate reminder.
            claim = db.execute(update(Task).where(Task.id == task_id, *pending).values(
                paused_reminder_on=today, updated_at=Task.updated_at,
            ))
            db.commit()
            if claim.rowcount != 1:
                continue

        try:
            sent = wx_send(wx_key, message) if wx_key else sendQQmessage(qq_key, message)
        except Exception:
            sent = False
        if not sent:
            app.logger.warning("暂停签到提醒发送失败（任务 #%s）", task_id)
