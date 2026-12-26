"""Email MCP tool list: names, descriptions and input schemas."""

from mcp.types import Tool

from src.constants import MANAGE_EMAIL_ACTIONS
from .config import _writing_style_guidance


def email_tools() -> list[Tool]:
    ACCOUNT_PROP = {
        "account": {
            "type": "string",
            "description": "Which email account to use (name, email, or id). "
                           "Omit to use the default account. Use list_email_accounts to discover available accounts.",
        },
    }
    return [
        Tool(
            name="list_email_accounts",
            description=(
                "List the email accounts configured in the app. Returns each account's "
                "name, email address, and whether it's the default. Use this first when "
                "the user asks about a specific inbox by name (e.g. 'check work')."
            ),
            inputSchema={"type": "object", "properties": {}, "required": []},
        ),
        Tool(
            name="list_emails",
            description=(
                "List unread or unresponded emails from the inbox. "
                "Returns subject, sender, date, and cached AI summary for each. "
                "Use this to check what emails need attention. "
                "Pass `account` to scan a non-default mailbox."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "folder": {
                        "type": "string",
                        "description": "IMAP folder to check (default: INBOX)",
                        "default": "INBOX",
                    },
                    "sent": {
                        "type": "boolean",
                        "description": "List the account's Sent folder (rows show To and the folder for read_email)",
                        "default": False,
                    },
                    "max_results": {
                        "type": "integer",
                        "description": "Maximum number of emails to return (default: 20)",
                        "default": 20,
                    },
                    "unresponded_only": {
                        "type": "boolean",
                        "description": "Only show emails without replies (default: false)",
                        "default": False,
                    },
                    "unread_only": {
                        "type": "boolean",
                        "description": "Only show unread emails. Default false so latest/all inbox requests match normal mail clients.",
                        "default": False,
                    },
                    "date_from": {
                        "type": "string",
                        "description": "Inclusive ISO date/datetime lower bound, e.g. 2026-07-01 for last-month filtering.",
                    },
                    "date_to": {
                        "type": "string",
                        "description": "Exclusive ISO date/datetime upper bound, e.g. 2026-08-01 for last-month filtering.",
                    },
                    **ACCOUNT_PROP,
                },
                "required": [],
            },
        ),
        Tool(
            name="scan_email_unsubscribes",
            description=(
                "Scan up to 500 newest email headers for likely spam/newsletter unsubscribe candidates. "
                "Returns reviewable candidates with UID, sender, subject, score, reasons, and "
                "List-Unsubscribe methods. This does not unsubscribe anything. After user approval, "
                "unsubscribe_email handles mailto methods and one-click (RFC 8058) web links. Other web "
                "links need a real browser, which the agent does not have: give the user the exact URL."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "folder": {"type": "string", "description": "IMAP folder to scan", "default": "INBOX"},
                    "limit": {"type": "integer", "description": "Maximum candidates to return", "default": 25},
                    "max_scan": {"type": "integer", "description": "How many newest messages to inspect, capped at 500 (default 500)", "default": 500},
                    **ACCOUNT_PROP,
                },
                "required": [],
            },
        ),
        Tool(
            name="scan_spam",
            description=(
                "Review recent inbox messages for likely spam/phishing. Returns "
                "candidate spam messages with UID, sender, subject, score, and "
                "reasons. This does not move/delete/block anything; ask the user "
                "to confirm before using manage_email action=junk or action=block."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "folder": {"type": "string", "description": "IMAP folder to scan", "default": "INBOX"},
                    "limit": {"type": "integer", "description": "Maximum candidates to return", "default": 10},
                    "max_scan": {"type": "integer", "description": "How many newest messages to inspect", "default": 100},
                    **ACCOUNT_PROP,
                },
                "required": [],
            },
        ),
        Tool(
            name="unsubscribe_email",
            description=(
                "Execute one approved unsubscribe action for an email UID. Mailto methods send the "
                "unsubscribe email; web links marked one-click (RFC 8058 List-Unsubscribe-Post) are done "
                "with one HTTPS POST to a public address. Any other web link needs a real browser, which "
                "the agent does not have: the result gives the exact URL for the user to open."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "uid": {"type": "string", "description": "Email UID from scan_email_unsubscribes/list_emails"},
                    "folder": {"type": "string", "description": "IMAP folder", "default": "INBOX"},
                    "method_index": {"type": "integer", "description": "Unsubscribe method index from scan_email_unsubscribes", "default": 0},
                    **ACCOUNT_PROP,
                },
                "required": ["uid"],
            },
        ),
        Tool(
            name="download_attachment",
            description=(
                "Download an email attachment to the local disk so you can read it. "
                "Returns readable text inline for PDF, DOCX, XLSX and text attachments, plus a local path. "
                "Use this when you need to review a document, spreadsheet, or other "
                "file attached to an email."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "uid": {"type": "string", "description": "Email UID from list_emails"},
                    "index": {"type": "integer", "description": "Attachment index (from read_email's attachments list)"},
                    "folder": {"type": "string", "description": "IMAP folder (default: INBOX)", "default": "INBOX"},
                    **ACCOUNT_PROP,
                },
                "required": ["uid", "index"],
            },
        ),
        Tool(
            name="send_email",
            description=(
                "Send a new email via SMTP. Provide recipient(s), subject, and body. "
                "This sends: to the user's own address at once; to others after the reviewer clears it "
                "(else it is staged for the user's OK in Email > Scheduled). For normal assistant-written email, prefer "
                "draft_email so the user can review and send from Outis. "
                "For replying to an existing thread, use reply_to_email instead. "
                "Pass `account` to send from a non-default mailbox."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "to": {"type": "string", "description": "Recipient email address(es), comma-separated"},
                    "subject": {"type": "string", "description": "Email subject line"},
                    "body": {"type": "string", "description": "Plain text body"},
                    "cc": {"type": "string", "description": "CC address(es), comma-separated (optional)"},
                    "bcc": {"type": "string", "description": "BCC address(es), comma-separated (optional)"},
                    **ACCOUNT_PROP,
                },
                "required": ["to", "subject", "body"],
            },
        ),
        Tool(
            name="draft_email",
            description=(
                "Create a new email compose draft document. This DOES NOT send. "
                "Use this as the default way to write an email for the user: it opens "
                "a reviewable email document with To/Cc/Bcc/Subject/body, and the user "
                "can edit or press Send in Outis. "
                "For a reply to an existing email use draft_email_reply instead, preserving its thread. "
                f"{_writing_style_guidance()}"
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "to": {"type": "string", "description": "Recipient email address(es), comma-separated"},
                    "subject": {"type": "string", "description": "Email subject line"},
                    "body": {"type": "string", "description": "Draft body"},
                    "cc": {"type": "string", "description": "CC address(es), comma-separated (optional)"},
                    "bcc": {"type": "string", "description": "BCC address(es), comma-separated (optional)"},
                    "title": {"type": "string", "description": "Optional document title"},
                    **ACCOUNT_PROP,
                },
                "required": ["to", "subject", "body"],
            },
        ),
        Tool(
            name="reply_to_email",
            description=(
                "Reply to an existing email by UID. This sends once the reviewer clears it "
                "(else it is staged for the user's OK in Email > Scheduled). Do NOT use "
                "for normal 'write/draft a reply saying X' requests; use "
                "draft_email_reply so the user can review and send from Outis. "
                "Only use this when the user explicitly says to send now. Automatically threads the reply with "
                "In-Reply-To and References headers, prefixes 'Re:' on the subject, and "
                "uses the original sender as the recipient. Set reply_all=true to also CC "
                "the original To/Cc recipients. For follow-up 'reply ...' requests, use "
                "the exact UID from the latest list_emails/read_email result; never invent UID 1."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "uid": {"type": "string", "description": "Exact Email UID from list_emails/read_email; never invent UID 1"},
                    "body": {"type": "string", "description": "Reply body text"},
                    "folder": {"type": "string", "description": "IMAP folder (default: INBOX)", "default": "INBOX"},
                    "reply_all": {"type": "boolean", "description": "Reply to all recipients (default: false)", "default": False},
                    **ACCOUNT_PROP,
                },
                "required": ["uid", "body"],
            },
        ),
        Tool(
            name="draft_email_reply",
            description=(
                "Create an email reply draft document for an existing email UID. "
                "This DOES NOT send. It threads the draft with In-Reply-To/References, "
                "prefills the recipient and subject, and stores source email metadata so "
                "the user can review and send from the normal email composer. "
                "Compose a complete contextual reply body, not just the user's shorthand instruction. "
                "Use the original message and saved writing style; do not invent commitments. "
                f"{_writing_style_guidance()}"
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "uid": {"type": "string", "description": "Exact Email UID from list_emails/read_email; never invent UID 1"},
                    "body": {"type": "string", "description": "Draft reply body text"},
                    "folder": {"type": "string", "description": "IMAP folder (default: INBOX)", "default": "INBOX"},
                    "reply_all": {"type": "boolean", "description": "Reply to all recipients (default: false)", "default": False},
                    "title": {"type": "string", "description": "Optional document title"},
                    **ACCOUNT_PROP,
                },
                "required": ["uid", "body"],
            },
        ),
        Tool(
            name="manage_email",
            description=(
                "Change the state of one or more emails, or manage blocked senders. "
                "Pass the exact UIDs from the latest list_emails/search_emails/read_email "
                "result in `uids` (one call for many messages; never loop one at a time), "
                "or `all_unread: true` for every unread message in the folder. "
                "Actions: delete (moves to Trash), archive, unarchive (Archive -> INBOX), "
                "read, unread, junk (move to Junk/Spam), favorite, unfavorite, done, undone, "
                "block (record a sender block rule; `sender` or `uids`, optionally moves "
                "matching current messages to Junk), unblock (`sender`), list_blocked. "
                "For suspected spam, show the candidates and reasons and get user "
                "confirmation before junk, delete or block. Always pass account when the "
                "messages came from a named account such as Gmail."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": list(MANAGE_EMAIL_ACTIONS)},
                    "uids": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Email UIDs from the latest list/search/read result.",
                    },
                    "all_unread": {
                        "type": "boolean",
                        "description": "Message actions: operate on every unread message in the folder (ignores uids).",
                        "default": False,
                    },
                    "folder": {"type": "string", "description": "Source folder (default INBOX; unarchive defaults to Archive)"},
                    "sender": {"type": "string", "description": "Sender email address for block/unblock"},
                    "reason": {"type": "string", "description": "block: short reason, e.g. phishing or unsolicited sales"},
                    "move_existing": {"type": "boolean", "description": "block: move matching current messages to Junk", "default": True},
                    **ACCOUNT_PROP,
                },
                "required": ["action"],
            },
        ),
        Tool(
            name="search_emails",
            description=(
                "Search emails by free-text query (sender, subject, or body). "
                "Walks INBOX + Sent + Archive by default so older threads are findable, "
                "not just recent unread. Use this whenever the user names a person or "
                "topic that isn't in the most recent inbox slice — e.g. 'Sara Sotheby's', "
                "'invoice from EY', 'last email about the property'. Returns matching "
                "emails with their UIDs so you can read_email or reply_to_email."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Free-text query. Matches FROM, SUBJECT, and body TEXT.",
                    },
                    "folders": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Folders to search (default: INBOX, Sent, Archive)",
                    },
                    "max_results": {
                        "type": "integer",
                        "description": "Max results per folder (default: 20)",
                        "default": 20,
                    },
                    "date_from": {
                        "type": "string",
                        "description": "Inclusive ISO date/datetime lower bound, e.g. 2026-07-01 for last-month filtering.",
                    },
                    "date_to": {
                        "type": "string",
                        "description": "Exclusive ISO date/datetime upper bound, e.g. 2026-08-01 for last-month filtering.",
                    },
                    **ACCOUNT_PROP,
                },
                "required": ["query"],
            },
        ),
        Tool(
            name="read_email",
            description=(
                "Read the full content of a specific email. "
                "Provide either the UID (from list_emails) or a Message-ID. "
                "Returns the subject, sender, date, and full body text."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "uid": {
                        "type": "string",
                        "description": "Email UID from list_emails results",
                    },
                    "message_id": {
                        "type": "string",
                        "description": "RFC Message-ID header value",
                    },
                    "folder": {
                        "type": "string",
                        "description": "IMAP folder (default: INBOX)",
                        "default": "INBOX",
                    },
                    **ACCOUNT_PROP,
                },
                "required": [],
            },
        ),
    ]
