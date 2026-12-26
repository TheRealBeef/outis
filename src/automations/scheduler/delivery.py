"""Run results out: notifications, alerts, chat / email / document / MCP delivery."""

import json
import logging
import re
import uuid
from src.constants import AUTOMATION_DEFAULT_OUTPUT_TARGET, MAIL_ORIGIN, AUTOMATIONS_CHAT_FOLDER
from src.automations import scheduler as _sched
from .context import _RUN_INFO, _alert_text, _delivery_error_text, _keep_in_automations_folder, run_open_link
from .outcomes import _app_channel_on, is_infra_action
from .tools import _normalize_chat_endpoint

logger = logging.getLogger(__name__)


class _DeliveryMixin:
    """Delivers run results and notifications."""

    def add_notification(self, automation_name: str, status: str, automation_id: str = None, owner: str = None, body: str = None,
                         log_note: str = "", open: str = "", *, source: str = None, chat_id: str = None,
                         item_id: str = None, web: bool = True, kind: str = None, app: bool = False,
                         data: dict = None, quiet: bool = False, app_auto: bool = True):
        """Store automation-run notification tagged with owner.

        log_note only on logged copy.
        """
        timestamp = _sched._utcnow()
        notification = {
            "automation_name": automation_name,
            "status": status,
            "automation_id": automation_id,
            "owner": owner,
            "body": (body[:500] + "…") if body and len(body) > 500 else body,
            "timestamp": timestamp.isoformat() + "Z",
            "automation_type": self._notification_automation_type(automation_id),
        }
        if open:
            notification["open"] = str(open)[:500]
        from src.notify import feed as notification_feed
        auto_app = app_auto and not app and not str(automation_id or "").startswith("notify:") and _app_channel_on(
            notification_feed.source_of(automation_id, status), owner)
        if auto_app and not quiet:
            try:
                from src.notify.notifications import app_quiet, web_shows
                quiet = web_shows(automation_id, kind) and app_quiet(owner)
            except Exception:
                quiet = False
        feed_id = notification_feed.add(
            owner=owner, title=automation_name or "Untitled automation", body=body, status=status or "success",
            source=source, automation_id=automation_id, automation_type=notification["automation_type"], chat_id=chat_id,
            item_id=item_id or (automation_id if automation_id and not str(automation_id).startswith("notify:") else None),
            url=notification.get("open"), web=web, kind=kind, app=app or auto_app,
            data=data, quiet=bool(quiet) and bool(app or auto_app) and bool(web))
        notification["id"] = feed_id
        if auto_app and feed_id:
            try:
                from src.notify import app_events
                app_events.publish_item(notification_feed.get(feed_id))
            except Exception:
                logger.debug("app event for an automation entry failed", exc_info=True)
        if web:
            self._pending_notifications.append(notification)
        try:
            from core.database import SessionLocal, NotificationLog
            with SessionLocal() as db:
                db.add(NotificationLog(
                    id=uuid.uuid4().hex,
                    owner=owner,
                    automation_name=automation_name or "Untitled automation",
                    automation_id=automation_id,
                    status=status or "success",
                    body="\n\n".join(p for p in (notification["body"], log_note) if p) or None,
                    timestamp=timestamp,
                ))
                db.commit()
        except Exception:
            # DB write never blocks live notification
            logger.warning("Could not persist automation notification", exc_info=True)
        if len(self._pending_notifications) > 50:
            self._pending_notifications = self._pending_notifications[-50:]
        return feed_id

    @staticmethod
    def _notification_automation_type(automation_id) -> str | None:
        if not automation_id or str(automation_id).startswith("notify:"):
            return None
        try:
            from core.database import SessionLocal, Automation
            with SessionLocal() as db:
                row = db.query(Automation.automation_type).filter(Automation.id == automation_id).first()
            return (row[0] or "llm") if row else None
        except Exception:
            return None

    def pop_notifications(self, owner: str = None) -> list:
        """Return and clear pending in-process notifications.

        Clients read src/notify/feed.py instead.
        """
        if owner is None:
            notes = self._pending_notifications[:]
            self._pending_notifications.clear()
            return notes
        # strict owner scope; no null-owner leak
        keep, take = [], []
        for n in self._pending_notifications:
            if n.get("owner") == owner:
                take.append(n)
            else:
                keep.append(n)
        self._pending_notifications = keep
        return take

    def _push_alert(self, source: str, title: str, body: str, *, owner: str | None = None,
                    priority: str = "high", tags: str = "", feed_id=None, kind: str = "",
                    data: dict | None = None, attachments: list | None = None) -> None:
        """Background alert via src/notify/notifications.py.

        Browser channel left out (caller adds in-app entry).
        """
        try:
            from src.notify import notifications
            self._spawn(notifications.notify(source, title, body, owner=owner, priority=priority,
                                             tags=tags, exclude=("browser",), feed_id=feed_id,
                                             kind=kind, data=data, attachments=attachments or None))
        except Exception:
            logger.debug("automation alert not sent", exc_info=True)

    def _notify_failure(self, automation, error_text, attempts, *, name=None, owner=None, run_id=None,
                        status: str = "error", unreachable: bool = False):
        """Final failure: tell owner in app and on "failures" channels.

        Gate: muted -> none; fewer than ``alert_after`` failed runs in a row -> none (``unreachable``: the
        caller's grace window decides instead); then one alert per incident, repeats only in history."""
        name = name or getattr(automation, "name", None) or "Untitled automation"
        owner = owner if owner is not None else getattr(automation, "owner", None)
        if (getattr(automation, "id", None) in self._attr("_quiet_tests", set)
                or self.is_dry_run(getattr(automation, "id", None))):  # Dry runs never alert
            logger.info("Test run of '%s' failed; no alert (test runs never alert)", name)
            return
        from src.automations import incidents as _incidents
        if _incidents.muted(automation):
            logger.info("Automation '%s' failed; alerts muted", name)
            return
        streak = max(1, int(getattr(automation, "consecutive_failures", 0) or 0))
        need = _incidents.alert_after(automation)
        if not unreachable and streak < need:
            logger.info("Automation '%s' failed (%d of %d in a row before an alert)", name, streak, need)
            return
        tries = f" after {attempts} attempt{'s' if attempts != 1 else ''}" if attempts > 1 else ""
        prefix = ("Not delivered" if status == "delivery_failed" else
                  f"Failed {streak} times in a row" if streak > 1 and not unreachable else f"Failed{tries}")
        try:
            incident = _incidents.record_failure(getattr(automation, "id", None), error_text,
                                                 per_streak=is_infra_action(automation))
        except Exception:
            logger.debug("automation incident bookkeeping failed", exc_info=True)
            incident = {"alert": True, "repeat": False}
        if not incident.get("alert"):
            logger.info("Automation '%s' failed again (%s times in this incident); alert held back",
                        name, incident.get("count"))
            return
        if incident.get("repeat"):
            prefix = f"Still failing ({incident.get('count')} failed runs since {str(incident.get('since') or '')[:16]} UTC)"
        body = f"{prefix}: {(error_text or 'unknown error')[:400]}"
        fid = self.add_notification(name, status, getattr(automation, "id", None), owner=owner, body=body,
                                    open=run_open_link(getattr(automation, "id", None), run_id))
        title = "Automation result not delivered" if status == "delivery_failed" else "Automation failed"
        self._push_alert("failures", f"{title}: {name}", f"{prefix}: {_alert_text(error_text)}",
                         owner=owner, tags="x", feed_id=fid)

    def _note_recovery(self, automation) -> None:
        """Good run (or nothing to do) resolves the failure everywhere; one "works again" note when an alert went out."""
        try:
            from src.automations.incidents import resolve
            incident = resolve(getattr(automation, "id", None), getattr(automation, "owner", None),
                               reason="recovered")["incident"]
        except Exception:
            logger.debug("automation failure not resolved on recovery", exc_info=True)
            return
        if not incident or is_infra_action(automation):
            return
        name = getattr(automation, "name", None) or "Untitled automation"
        count = int(incident.get("count") or 1)
        body = f"Working again after {count} failed run{'s' if count != 1 else ''}."
        fid = self.add_notification(name, "recovered", getattr(automation, "id", None),
                                    owner=getattr(automation, "owner", None), body=body)
        self._push_alert("failures", f"Automation recovered: {name}", body,
                         owner=getattr(automation, "owner", None),
                         priority="default", tags="white_check_mark", feed_id=fid)

    async def _deliver_safely(self, automation, result, db, model=None, *, output_override=None, choice=None,
                              server_check=None) -> str:
        """Deliver, report "delivered" / "failed: <reason>"; never errors run."""
        try:
            status = await self._deliver_automation_result(automation, result, db, model=model, output_override=output_override,
                                                     choice=choice, server_check=server_check)
        except Exception as exc:
            logger.warning("Automation '%s' delivery failed: %s", getattr(automation, "name", "?"), exc, exc_info=True)
            try:
                db.rollback()
            except Exception:
                pass
            status = f"failed: {_delivery_error_text(exc)}"[:500]
            primary_failed = True
        else:
            primary_failed = False
        also = getattr(automation, "save_to", None)
        if also and output_override is None and (choice or {}).get("mode") != "quiet":
            error = self._save_to_doc(automation, also, result, db)
            if error:
                logger.warning("Automation '%s' save to document failed: %s", getattr(automation, "name", "?"), error)
                status = (f"{status}; document: {error}" if primary_failed or str(status or "").startswith("failed")
                          else f"failed: document: {error}")[:500]
        # "" = nothing sent; never reported "delivered"
        return status

    def _save_to_doc(self, automation, target, result, db) -> str:
        """Save answer to Library doc target; "" or reason."""
        from src.automations.doc_delivery import save_answer
        try:
            hop = int(self._attr("_run_hop", dict).get(getattr(automation, "id", None), 0) or 0)
            ctx = self._delivery_ctx(automation)
            saved = save_answer(db, automation, target, result, tz_name=_sched._resolve_automation_timezone(db, automation), hop=hop + 1,
                                job=(ctx or {}).get("job"))
        except Exception as exc:
            try:
                db.rollback()
            except Exception:
                pass
            return _delivery_error_text(exc)
        if saved:
            from src.automations import run_changes as _run_changes
            if saved.get("kind") == "note":
                self._note_delivery(automation, _run_changes.delivery(
                    "note", f"Saved the result to wiki page {saved.get('title') or ''}".strip(), vault=True))
            else:
                did = str(saved.get("id") or "")
                verb = "Created document" if saved.get("created") else "Added a section to document"
                self._note_delivery(automation, _run_changes.delivery(
                    "document", f"{verb} {saved.get('title') or ''}".strip(),
                    links=[{"label": saved.get("title") or "Document", "href": f"#document-{did}"}],
                    doc={"id": did, "version": saved.get("version") or 0,
                         "action": "create" if saved.get("created") else "append", "title": saved.get("title")}))
        return ""

    def _delivery_ctx(self, automation):
        """Current delivery context ({"job", "recs"}), or None."""
        try:
            return self._attr("_delivery_recs", dict).get(getattr(automation, "id", None))
        except Exception:
            return None

    def _note_delivery(self, automation, rec) -> None:
        ctx = self._delivery_ctx(automation)
        if isinstance(ctx, dict):
            ctx["recs"].append(rec)

    async def _deliver_automation_result(self, automation, result: str, db, model: str = None, *, output_override=None,
                                   choice=None, server_check=None):
        """Deliver result per output_target.

        Returns "delivered", "" or "failed: <reason>"; exceptions propagate.
        """
        if server_check is None:
            server_check = list(getattr(result, "server_check", None) or [])
        from core.database import Session as DbSession, ChatMessage
        from core.models import ChatMessage as MemChatMessage

        output = output_override or automation.output_target or AUTOMATION_DEFAULT_OUTPUT_TARGET
        status = "delivered"
        push = choice or {}
        push_title = push.get("title") or automation.name or "Automation"
        if output in ("inbox", "none"):
            return ""
        if push.get("mode") == "quiet" and (output != "session" or not str(result or "").strip()):
            return ""
        if (
            output == "session"
            and (getattr(automation, "automation_type", "") or "") == "action"
            and (getattr(automation, "action", "") or "") in self._SILENT_ACTIONS
        ):
            return ""
        if output.startswith("mcp__"):
            return await self._deliver_via_mcp(output, automation, result)

        if self._is_email_output_target(output):
            await self._deliver_via_email(output, automation, result)
            return status

        if output.startswith("chat:"):
            error = self._deliver_to_chat(output.split(":", 1)[1].strip(), automation, result, db)
            if error:
                logger.warning("Automation '%s' chat delivery failed: %s", automation.name, error)
                status = f"failed: chat: {error}"[:500]
            return status

        if output[:4].lower() == "doc:" or output[:5].lower() == "note:":
            error = self._save_to_doc(automation, output, result, db)
            if error:
                logger.warning("Automation '%s' document delivery failed: %s", automation.name, error)
                status = f"failed: document: {error}"[:500]
            return status

        if output == "notification":
            return status

        if output == "app":
            from src.notify import notifications
            run_id = (_RUN_INFO.get() or {}).get("run_id") if isinstance(_RUN_INFO.get(), dict) else None
            info = _RUN_INFO.get() if isinstance(_RUN_INFO.get(), dict) else {}
            pictures = [i for m in (info.get("messages") or []) if isinstance(m, dict)
                        for i in (m.get("attach") or []) if isinstance(i, dict)]
            notifications.spawn("automation_results", push_title, notifications.summary_text(result) or push_title,
                                owner=automation.owner or None, channels=["app"], force=True,
                                open=run_open_link(automation.id, run_id), ref=str(run_id or automation.id),
                                priority="high" if str(push.get("priority") or "") in ("4", "5") else "default",
                                **({"attachments": pictures} if pictures else {}))
            return status

        if output != "session":
            return ""

        endpoint_url = automation.endpoint_url
        model_name = model or automation.model
        if not endpoint_url or not model_name:
            try:
                resolved_url, resolved_model = self._resolve_defaults(db, automation.owner)
                endpoint_url = endpoint_url or resolved_url
                model_name = model_name or resolved_model
            except Exception:
                pass

        endpoint_url = _normalize_chat_endpoint(endpoint_url)

        session_id = automation.session_id
        if not (session_id and _keep_in_automations_folder(db, session_id)):
            session_id = str(uuid.uuid4())
            sess = DbSession(
                id=session_id,
                name=f"[Automation] {automation.name}",
                endpoint_url=endpoint_url or "",
                model=model_name or "",
                owner=automation.owner,
                folder=AUTOMATIONS_CHAT_FOLDER,
                created_at=_sched._utcnow(),
                updated_at=_sched._utcnow(),
            )
            db.add(sess)
            automation.session_id = session_id
            db.commit()
            if self._session_manager:
                try:
                    self._session_manager.ensure_automation_session(
                        session_id, f"[Automation] {automation.name}", endpoint_url, model_name,
                        owner=automation.owner, automation=automation
                    )
                except Exception:
                    pass

        meta = {}
        if model_name:
            meta["model"] = model_name
        answer_id = ""

        if self._session_manager and session_id:
            try:
                self._session_manager.add_message(
                    session_id,
                    MemChatMessage(
                        "user",
                        automation.prompt or f"[Automation] {automation.name}",
                        metadata=dict(meta, automation_run=True),
                    ),
                )
                answer_msg = MemChatMessage(
                    "assistant",
                    result or "",
                    metadata=dict(meta, **({"server_check": server_check} if server_check else {})),
                )
                self._session_manager.add_message(session_id, answer_msg)
                answer_id = (answer_msg.metadata or {}).get("_db_id") or ""
            except Exception as exc:
                logger.exception("Failed to deliver automation %s through SessionManager", automation.id)
                status = f"failed: session: {_delivery_error_text(exc)}"[:500]
        else:
            msg_meta = json.dumps(dict(meta, automation_run=True))
            user_msg = ChatMessage(
                id=str(uuid.uuid4()),
                session_id=session_id,
                role="user",
                content=automation.prompt or f"[Automation] {automation.name}",
                timestamp=_sched._utcnow(),
                meta_data=msg_meta,
            )
            assistant_msg = ChatMessage(
                id=str(uuid.uuid4()),
                session_id=session_id,
                role="assistant",
                content=result or "",
                timestamp=_sched._utcnow(),
                meta_data=json.dumps(dict(meta, **({"server_check": server_check} if server_check else {}))),
            )
            db.add(user_msg)
            db.add(assistant_msg)
            db.commit()
            answer_id = assistant_msg.id
        return status

    def _deliver_to_chat(self, chat_id: str, automation, result: str, db) -> str:
        """Assistant message into owner's chat; "" or reason."""
        from core.database import Session as DbSession, ChatMessage
        from core.models import ChatMessage as MemChatMessage
        row = db.query(DbSession).filter(DbSession.id == chat_id).first() if chat_id else None
        if row is None or (row.owner or None) != (automation.owner or None):
            return "the chat no longer exists"
        try:
            from src.projects import store as _projects
            _info = _projects.project_of_session(chat_id, automation.owner or "")
        except Exception:
            _info = None
        if _info is not None and _info.get("status") != "active":
            return "the chat's project is archived"
        text = f"**[Automation] {automation.name}**\n\n{result or '(no output)'}"
        # Answer may carry outside content: wrap untrusted (arms tool gate; not authorization)
        meta = {"source": "automation output", "trusted": False, "tool_gate_untrusted": True,
                "automation_id": automation.id, "automation_name": automation.name}
        try:
            if self._session_manager:
                posted = MemChatMessage("assistant", text, metadata=dict(meta))
                self._session_manager.add_message(chat_id, posted)
                posted_id = (posted.metadata or {}).get("_db_id") or ""
            else:
                posted_id = str(uuid.uuid4())
                db.add(ChatMessage(id=posted_id, session_id=chat_id, role="assistant", content=text,
                                   timestamp=_sched._utcnow(), meta_data=json.dumps(meta)))
                db.commit()
        except Exception as exc:
            return _delivery_error_text(exc)
        from src.notify import app_events
        app_events.send_message(automation.owner, chat_id=chat_id, message_id=posted_id, title=automation.name or "Automation",
                                text=result or "(no output)", source="automation", notify_source="automation_results")
        from src.automations import run_changes as _run_changes
        self._note_delivery(automation, _run_changes.delivery(
            "chat", f"Posted the result to chat {row.name or ''}".strip(),
            links=[{"label": row.name or "Chat", "href": f"#session-{chat_id}"}],
            undo="A message posted to a chat stays; delete it in the chat if you need to."))
        return ""

    @staticmethod
    def _is_email_output_target(output: str) -> bool:
        target = (output or "").strip()
        if target in {"email", "email:self"}:
            return True
        if target.startswith("email:"):
            return True
        return bool(re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", target))

    async def _deliver_via_email(self, output: str, automation, result: str):
        """Send output via configured SMTP account."""
        from email.message import EmailMessage

        target = (output or "").strip()
        explicit = ""
        account_id = ""
        if target.startswith("email:"):
            explicit = target.split(":", 1)[1].strip()
            if "|account=" in explicit:
                explicit, account_id = explicit.split("|account=", 1)
                explicit = explicit.strip()
                account_id = account_id.strip()
            if explicit == "self":
                explicit = ""
        elif "@" in target:
            explicit = target

        try:
            from src.mail.routes import _resolve_send_config
            from src.mail.route_helpers import _send_smtp_message

            cfg = _resolve_send_config(account_id=account_id or None, owner=automation.owner or "")
            to_addr = explicit or cfg.get("from_address") or cfg.get("smtp_user") or ""
            if not to_addr:
                raise RuntimeError("No email recipient resolved for automation output")

            from_addr = cfg.get("from_address") or cfg.get("smtp_user") or to_addr
            msg = EmailMessage()
            msg["From"] = from_addr
            msg["To"] = to_addr
            msg["Subject"] = f"[Automation] {automation.name}"
            msg["X-Outis-Origin"] = MAIL_ORIGIN
            msg["X-Outis-Kind"] = "automation"
            msg["X-Outis-Ref"] = str(automation.id)
            msg.set_content(result or "")
            _send_smtp_message(cfg, from_addr, [to_addr], msg.as_string(), timeout=30)
            logger.info("Automation %s emailed result (recipient_set=%s, %sb)", automation.id, bool(to_addr), len(result or ""))
            from src.automations import run_changes as _run_changes
            self._note_delivery(automation, _run_changes.delivery(
                "email", f"Emailed the result to {to_addr}", undo="An email that was sent can't be unsent."))
        except Exception as e:
            logger.error("Automation %s email delivery failed: %s", automation.id, e, exc_info=True)
            raise

    async def _deliver_via_mcp(self, tool_name: str, automation, result: str):
        """Send result via MCP tool (e.g. Gmail send)."""
        from src.tools.utils import get_mcp_manager
        mcp = get_mcp_manager()
        if not mcp:
            logger.warning(f"Automation {automation.id}: MCP manager not available for delivery")
            return "failed: MCP manager not available"

        recipient = None
        try:
            from src.mail.route_helpers import _get_email_config
            cfg = _get_email_config(owner=automation.owner or "") or {}
            recipient = cfg.get("from_address") or None
        except Exception as _e:
            logger.debug(f"_deliver_via_mcp: email config lookup failed: {_e}")
        if not recipient and automation.owner and "@" in str(automation.owner):
            recipient = automation.owner

        args = {
            "subject": f"[Automation] {automation.name}",
            "body": result,
            "headers": {
                "X-Outis-Origin": MAIL_ORIGIN,
                "X-Outis-Kind": "automation",
                "X-Outis-Ref": str(automation.id),
            },
        }
        if recipient:
            args["to"] = recipient
            args["recipient"] = recipient
            args["email"] = recipient
            args["address"] = recipient
        else:
            logger.warning(
                f"Automation {automation.id}: no recipient resolved for MCP delivery via {tool_name} — "
                "set an email From address in Settings or give the automation an owner email."
            )
        try:
            mcp_result = await mcp.call_tool(tool_name, args)
            stderr = mcp_result.get("stderr", "")
            stdout = mcp_result.get("stdout", "")
            body_len = len(result or "")
            exit_code = mcp_result.get("exit_code", 0)
            if exit_code != 0:
                logger.warning(
                    f"Automation {automation.id} MCP delivery FAILED via {tool_name}: "
                    f"exit={exit_code} stderr={stderr[:400]!r} stdout={stdout[:400]!r}"
                )
                return f"failed: {tool_name} exit {exit_code}: {(stderr or stdout)[:300]}"
            else:
                logger.info(
                    f"Automation {automation.id} delivered via MCP tool {tool_name} "
                    f"(recipient_set={bool(recipient)}, body={body_len}b, reply={stdout[:200]!r})"
                )
                from src.automations import run_changes as _run_changes
                self._note_delivery(automation, _run_changes.delivery(
                    "mcp", f"Sent the result with {tool_name}", undo="Sent through another service; it can't be undone here."))
        except Exception as e:
            logger.error(f"Automation {automation.id} MCP delivery failed: {e}")
            return f"failed: {tool_name}: {_delivery_error_text(e)}"[:500]
        return "delivered"
