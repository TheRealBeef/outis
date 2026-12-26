"""Video timeline. Edit lists (``spec``), ffmpeg command building (``ffmpeg``), where edit lists live and the
media bin (``store``), sources and staging (``sources``), render jobs in the sandbox container (``jobs``),
agent helpers (``helpers``), routes (``routes``). ffmpeg never runs in the app: the app builds every command
line itself and runs it over the sandbox SSH transport."""
