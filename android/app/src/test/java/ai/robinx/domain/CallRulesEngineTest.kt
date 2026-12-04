package ai.robinx.domain

import ai.robinx.domain.model.CallRule
import ai.robinx.domain.model.RuleMode
import ai.robinx.domain.model.Schedule
import ai.robinx.domain.model.ScreeningAction
import ai.robinx.domain.model.ScreeningContext
import ai.robinx.domain.screening.CallRulesEngine
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Mirrors the backend's screening test table so device and server always agree.
 * Run with: ./gradlew :app:testDebugUnitTest
 */
class CallRulesEngineTest {

    private val engine = CallRulesEngine()
    private val screenUnknown = CallRule(
        id = "r1",
        name = "Screen unknown",
        mode = RuleMode.SCREEN_UNKNOWN,
        priority = 10,
    )

    @Test
    fun `unknown caller is screened`() {
        val decision = engine.evaluate(listOf(screenUnknown), ScreeningContext("+919876543210"))
        assertEquals(ScreeningAction.SCREEN_WITH_AI, decision.action)
    }

    @Test
    fun `contact rings by default`() {
        val decision = engine.evaluate(
            listOf(screenUnknown),
            ScreeningContext("+919876543210", isContact = true),
        )
        assertEquals(ScreeningAction.RING, decision.action)
    }

    @Test
    fun `blocked number is blocked before anything else`() {
        val decision = engine.evaluate(
            listOf(screenUnknown),
            ScreeningContext("+919876543210", isBlocked = true),
        )
        assertEquals(ScreeningAction.BLOCK, decision.action)
    }

    @Test
    fun `vip bypasses screening`() {
        val decision = engine.evaluate(
            listOf(screenUnknown),
            ScreeningContext("+919876543210", isContact = true, isVip = true),
        )
        assertEquals(ScreeningAction.RING, decision.action)
        assertTrue(decision.reason.contains("VIP"))
    }

    @Test
    fun `disabled rule does not match`() {
        val decision = engine.evaluate(
            listOf(screenUnknown.copy(enabled = false)),
            ScreeningContext("+919876543210"),
        )
        assertEquals(ScreeningAction.RING, decision.action)
    }

    @Test
    fun `carrier forwarding is never claimed active`() {
        val rule = CallRule(
            id = "f1",
            name = "Busy forward",
            mode = RuleMode.AI_ON_BUSY,
            appliesTo = "all",
        )
        val decision = engine.evaluate(
            listOf(rule),
            ScreeningContext("+919876543210", carrierForwardingSupported = false),
        )
        assertEquals(ScreeningAction.CARRIER_FORWARDING_REQUIRED, decision.action)
        assertTrue(decision.requiresCarrierAction)
    }

    @Test
    fun `overnight schedule window applies`() {
        val rule = screenUnknown.copy(
            schedule = Schedule(days = listOf("mon"), start = "21:00", end = "08:00"),
        )
        assertEquals(
            ScreeningAction.SCREEN_WITH_AI,
            engine.evaluate(
                listOf(rule),
                ScreeningContext("+9198", localHour = 23, weekday = "mon"),
            ).action,
        )
        assertEquals(
            ScreeningAction.RING,
            engine.evaluate(
                listOf(rule),
                ScreeningContext("+9198", localHour = 12, weekday = "mon"),
            ).action,
        )
    }

    @Test
    fun `lower priority number wins`() {
        val rules = listOf(
            CallRule(id = "low", name = "Ring", mode = RuleMode.RING, priority = 50, appliesTo = "all"),
            CallRule(id = "high", name = "Screen", mode = RuleMode.SCREEN_ALL, priority = 5, appliesTo = "all"),
        )
        assertEquals("high", engine.evaluate(rules, ScreeningContext("+9198")).ruleId)
    }
}
