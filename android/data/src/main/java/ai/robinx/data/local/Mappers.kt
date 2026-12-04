package ai.robinx.data.local

import ai.robinx.domain.model.CallRule
import ai.robinx.domain.model.RuleMode
import ai.robinx.domain.model.Schedule

/** Public mappers so the screening service can read Room entities directly. */
fun RuleEntity.toRuleModel(): CallRule = CallRule(
    id = id,
    name = name,
    mode = RuleMode.fromWire(mode),
    enabled = enabled,
    priority = priority,
    appliesTo = appliesTo,
    phoneNumber = phoneNumber,
    vipBypass = vipBypass,
    blocklistBypass = blocklistBypass,
    schedule = Schedule(
        days = scheduleDays.split(",").filter { it.isNotBlank() },
        start = scheduleStart,
        end = scheduleEnd,
    ),
    languages = languages.split(",").filter { it.isNotBlank() },
)
