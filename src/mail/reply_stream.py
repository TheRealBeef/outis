"""Stream only delimited email body, never reasoning."""
from core.sse import iter_events
import re


_NOT_EMAIL = re.compile(r'</?think\b|<\|[^>]*\|>|<<<', re.I)


class UnusableReply(ValueError):
    """No candidate gave usable email body."""


def reply_body(raw, *, complete=False, allow_bare=False):
    match = re.search(r'<<<\s*REPLY\s*>>>', raw, re.I)
    if not match:
        if not (complete and allow_bare):
            return ''
        body = re.sub(r'<<<\s*END\s*>>>\s*$', '', raw.strip(), flags=re.I).strip()
        return '' if _NOT_EMAIL.search(body) else body
    body = raw[match.end():]
    end = re.search(r'<<<\s*END\s*>>>', body, re.I)
    if complete and not end:
        return ''
    body = body[:end.start()] if end else body.split('<', 1)[0]
    if re.search(r'</?think\b', body, re.I):
        return ''
    return body.strip()


async def stream_reply(candidates, messages, emit, *, max_tokens=1536):
    from src.models.llm_core import stream_llm
    error = 'No usable reply returned'
    unusable = 0
    for url, model, headers in candidates:
        raw = ''
        visible = ''
        await emit({'type': 'reply', 'text': ''})
        try:
            async for chunk in stream_llm(url, model, messages, headers=headers,
                    temperature=0.3, max_tokens=max_tokens, timeout=120, thinking_mode='off'):
                for ev in iter_events(chunk):
                    if ev.is_error:
                        raise RuntimeError(ev.error_text)
                    event = ev.payload
                    if event is None:
                        continue
                    if event.get('error'):
                        raise RuntimeError(event['error'])
                    if event.get('thinking'):
                        continue
                    raw += event.get('delta') or ''
                    body = reply_body(raw)
                    if body != visible:
                        visible = body
                        await emit({'type': 'reply', 'text': body})
            if not reply_body(raw, complete=True):
                unusable += 1
                raise UnusableReply('Model returned analysis or an incomplete reply, not a finished email')
            return raw, model
        except Exception as exc:
            error = str(exc)
            await emit({'type': 'reply', 'text': ''})
    if unusable:
        raise UnusableReply(error)
    raise ValueError(error)
