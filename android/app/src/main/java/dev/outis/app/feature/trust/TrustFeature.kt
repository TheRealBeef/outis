package dev.outis.app.feature.trust

import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.feature.shell.FeatureEntry

/**
 * Trust review (static/js/trust/review.js, src/trust/routes/trust.py).
 * `ctx.arg`: an item key `store:id` (e.g. `chat:3f2a...`, `memory:42`, `wiki:<page id>`); opens that item's review.
 */
val trustFeature = FeatureEntry(
    key = "trust",
    label = "Trust",
    icon = OutisIcons.Trust,
    content = { ctx -> TrustScreen(ctx) },
)
