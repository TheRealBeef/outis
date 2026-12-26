import { icon as svgIcon } from '../../ui/widgets/icons.js';

export const _lazy = (name) => import('../../ui/boot/lazyModules.js').then(L => L.loaded(name));
export const _importRetry = (spec) => import('../../ui/boot/lazyModules.js').then(L => L.importRetry(spec));
export const _open = (load, fn, what) => import('../../ui/boot/lazyModules.js').then(L => L.lazyOpen(load, fn, what));

export const SEARCH_ICON = svgIcon('search', { size: null });
export const REPORT_ICON = svgIcon('file-text', { size: 14 });
export const CHAT_ABOUT_ICON = svgIcon('message-square', { size: 14 });
export const COPY_ICON = svgIcon('copy', { size: 12 });
export const NOTEBOOK_ICON = svgIcon('book-open-text', { size: 12 });
export const SKILL_ICON = svgIcon('graduation-cap', { size: 12 });
export const CHECK_ICON = svgIcon('check', { size: 12 });
export const EDIT_ICON = svgIcon('square-pen', { size: 13 });
export const MORE_ICON = svgIcon('ellipsis', { size: 14 });
export const BRANCH_ICON = svgIcon('split', { size: 13 });
export const TRASH_ICON = svgIcon('trash-2', { size: 14 });
export const PAPERCLIP_ICON = svgIcon('paperclip', { size: 12 });
export const CALENDAR_ICON = svgIcon('calendar-days', { size: 12 });
export const EMAIL_ICON = svgIcon('mail', { size: 12 });
export const RESEND_ICON = svgIcon('rotate-cw', { size: 13, cls: 'resend-message-icon' });
export const USER_MODE_AGENT_ICON = svgIcon('bot', { size: 12 });
export const USER_MODE_CHAT_ICON = svgIcon('message-square', { size: 12 });
