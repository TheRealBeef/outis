/** Calendar state shared across the calendar modules (assigned from more than one). */

import Storage from '../ui/boot/storage.js';

export const calState = {
  _open: false,
  _scrollToTodayOnOpen: false,
  _scrollToSelectedDayOnRender: false,
  _currentDate: new Date(),
  _allEvents: {},
  _fetchedRanges: [],
  _calendars: [],
  _soloList: '',
  _unschedOpen: Storage.getBool('cal-unsched-open'),
  _unschedItems: [],
  _unschedLoaded: false,
  _filtersCollapsed: Storage.getBool('cal-filters-collapsed'),
  _weekStartSun: Storage.get('cal-week-start') === 'sun',
  _selectedDay: null,
  _selectedWeekSlot: null,
  _view: 'month',
  _searchQuery: '',
  _escHandler: null,
  _modal: null,
  _toolbarClockTimer: null,
  _dragUid: null,
  _dragGrabDay: null,
  _slideDir: 0,
  // calendar-refresh bumps this; stale fetches don't land.
  _fetchGen: 0,
  _bootFetched: false,
  _seenOnFetch: false,
  _qaPendingRestore: null,
  // Quick-add active: mobile can't reopen keyboard, so defer render to blur.
  _renderPending: false,
  _qaSubmitting: false,
  _dragTodoId: null,
  _taskEditor: null,
  _highlightEventUid: null,
};
