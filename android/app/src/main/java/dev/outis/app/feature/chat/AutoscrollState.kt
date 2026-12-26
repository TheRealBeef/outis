package dev.outis.app.feature.chat

/**
 * Autoscroll rule ported from the web:
 * - follow the stream until the user scrolls up;
 * - content growing, collapsing or re-rendering never stops following;
 * - reaching the bottom again (by any means) resumes following;
 * - "Jump to latest" resumes following.
 *
 * Pure state so it is unit-tested; the composable feeds it scroll observations.
 */
class AutoscrollState(initialFollowing: Boolean = true) {
    var following: Boolean = initialFollowing
        private set

    /**
     * One scroll-position observation.
     * @param atBottom the last item's end is visible (within a small slop).
     * @param userScrolling a user drag or the fling that follows it is in progress
     *   (programmatic scrolls and layout changes are not user scrolls).
     */
    fun onScrollObserved(atBottom: Boolean, userScrolling: Boolean) {
        if (atBottom) {
            following = true
        } else if (userScrolling) {
            following = false
        }
    }

    /** Content changed size. Returns true when the view should scroll to the end now. */
    fun onContentChanged(): Boolean = following

    fun jumpToLatest() {
        following = true
    }

    /** "Jump to latest" is shown only while not following. */
    val showJumpButton: Boolean get() = !following
}
