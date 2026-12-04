package ai.robinx.domain.screening

import ai.robinx.domain.model.CallRule
import ai.robinx.domain.model.RuleMode
import ai.robinx.domain.model.ScreeningAction
import ai.robinx.domain.model.ScreeningContext
import ai.robinx.domain.model.ScreeningDecision
import java.time.LocalTime

/**
 * On-device screening rule evaluation.
 *
 * This is a pure function with no Android or network dependency, so it can run
 * inside CallScreeningService's response window and be unit-tested on the JVM.
 * It mirrors the backend engine in `services/screening.py`; keep the two in sync
 * (both are covered by tests with the same table of cases).
 */
class CallRulesEngine {

    fun evaluate(rules: List<CallRule>, context: ScreeningContext): ScreeningDecision {
        val active = rules.filter { it.enabled }.sortedBy { it.priority }

        if (context.isBlocked) {
            val bypassed = context.isVip && active.any { it.vipBypass }
            if (!bypassed) {
                val rule = active.firstOrNull { !it.blocklistBypass }
                if (rule != null) {
                    return ScreeningDecision(
                        action = ScreeningAction.BLOCK,
                        reason = "Number is on the blocklist",
                        ruleId = rule.id,
                        ruleName = rule.name,
                    )
                }
            }
        }

        if (context.isVip) {
            active.firstOrNull { it.vipBypass }?.let { rule ->
                return ScreeningDecision(
                    action = ScreeningAction.RING,
                    reason = "VIP contact bypasses AI screening",
                    ruleId = rule.id,
                    ruleName = rule.name,
                )
            }
        }

        for (rule in active) {
            if (!applies(rule, context)) continue
            if (!inWindow(rule, context)) continue

            val reason = "Matched rule '${rule.name}' (${rule.mode.label})"

            when (rule.mode) {
                RuleMode.RING -> return ScreeningDecision(
                    ScreeningAction.RING, reason, rule.id, rule.name,
                )

                RuleMode.BLOCK -> return ScreeningDecision(
                    ScreeningAction.BLOCK, reason, rule.id, rule.name,
                )

                RuleMode.AI_ON_NO_ANSWER,
                RuleMode.AI_ON_BUSY,
                RuleMode.AI_ON_UNREACHABLE,
                RuleMode.ANSWER_UNKNOWN_CLOUD,
                -> {
                    // Forwarding is a carrier setting: the app can only tell the
                    // owner which forwarding to enable. It is never reported as
                    // already active.
                    if (!context.carrierForwardingSupported) {
                        return ScreeningDecision(
                            action = ScreeningAction.CARRIER_FORWARDING_REQUIRED,
                            reason = "$reason — requires carrier call forwarding, unavailable on this line",
                            ruleId = rule.id,
                            ruleName = rule.name,
                            requiresCarrierAction = true,
                        )
                    }
                    return ScreeningDecision(
                        action = ScreeningAction.CARRIER_FORWARDING_REQUIRED,
                        reason = reason,
                        ruleId = rule.id,
                        ruleName = rule.name,
                        answerWithAi = true,
                        routeToCloud = true,
                        requiresCarrierAction = true,
                    )
                }

                RuleMode.SCREEN_UNKNOWN,
                RuleMode.SCREEN_ALL,
                RuleMode.ALLOW_CONTACTS,
                RuleMode.SCHEDULED_AI,
                -> return ScreeningDecision(
                    action = ScreeningAction.SCREEN_WITH_AI,
                    reason = reason,
                    ruleId = rule.id,
                    ruleName = rule.name,
                    answerWithAi = true,
                )
            }
        }

        return ScreeningDecision(ScreeningAction.RING, "No enabled rule matched; default is to ring")
    }

    private fun applies(rule: CallRule, context: ScreeningContext): Boolean =
        when (rule.appliesTo) {
            "all" -> true
            "contact" -> context.isContact
            "number" -> rule.phoneNumber != null && rule.phoneNumber == context.number
            else -> !context.isContact
        }

    private fun inWindow(rule: CallRule, context: ScreeningContext): Boolean {
        val schedule = rule.schedule
        if (schedule.days.isEmpty() && schedule.start == null) return true

        if (schedule.days.isNotEmpty() && context.weekday != null) {
            if (schedule.days.none { it.take(3).equals(context.weekday.take(3), ignoreCase = true) }) {
                return false
            }
        }

        val start = schedule.start ?: return true
        val end = schedule.end ?: return true
        val hour = context.localHour ?: return true
        return runCatching {
            val s = LocalTime.parse(start)
            val e = LocalTime.parse(end)
            val now = LocalTime.of(hour, 0)
            if (s <= e) !now.isBefore(s) && !now.isAfter(e) else !now.isBefore(s) || !now.isAfter(e)
        }.getOrDefault(true)
    }
}
