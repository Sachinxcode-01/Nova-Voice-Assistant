package com.nova.assistant

import com.nova.assistant.actions.CallAlarmController
import com.nova.assistant.apps.instagram.InstagramController
import com.nova.assistant.core.NovaSystemPrompt
import com.nova.assistant.data.NovaAppSettings
import com.nova.assistant.offline.OfflineCommandExecutor
import com.nova.assistant.tools.NovaToolExecutor
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ControllersAndMultiTaskTest {

    @Test
    fun callAlarmHelpers_formatAndFilterProperly() {
        assertEquals("missed", CallAlarmController.normalizeCallFilter("miss"))
        assertEquals("incoming", CallAlarmController.normalizeCallFilter("received"))
        assertEquals("outgoing", CallAlarmController.normalizeCallFilter("dialed"))
        assertEquals("all", CallAlarmController.normalizeCallFilter("unknown"))

        assertTrue(CallAlarmController.matchesCallFilter("missed", "missed"))
        assertTrue(CallAlarmController.matchesCallFilter("incoming", "all"))
        assertFalse(CallAlarmController.matchesCallFilter("outgoing", "missed"))

        assertEquals("0s", CallAlarmController.formatDuration(0L))
        assertEquals("45s", CallAlarmController.formatDuration(45L))
        assertEquals("2m 5s", CallAlarmController.formatDuration(125L))

        assertEquals("12:05 AM", CallAlarmController.formatAlarmTime(0, 5))
        assertEquals("7:30 AM", CallAlarmController.formatAlarmTime(7, 30))
        assertEquals("12:00 PM", CallAlarmController.formatAlarmTime(12, 0))
        assertEquals("9:15 PM", CallAlarmController.formatAlarmTime(21, 15))
    }

    @Test
    fun instagramController_buildsExpectedUrls() {
        assertEquals("https://www.instagram.com/", InstagramController.buildTargetUrl("home"))
        assertEquals("https://www.instagram.com/", InstagramController.buildTargetUrl("stories"))
        assertEquals("https://www.instagram.com/reels/", InstagramController.buildTargetUrl("reels"))
        assertEquals("https://www.instagram.com/direct/inbox/", InstagramController.buildTargetUrl("dm"))
        assertEquals("https://www.instagram.com/explore/", InstagramController.buildTargetUrl("explore"))
        assertEquals("https://www.instagram.com/accounts/activity/", InstagramController.buildTargetUrl("activity"))
        assertEquals("https://www.instagram.com/sachin_dev/", InstagramController.buildTargetUrl("@sachin_dev"))
    }

    @Test
    fun toolExecutor_classifiesUiVsBackgroundTools() {
        assertTrue(NovaToolExecutor.isUiTool("instagram_control"))
        assertTrue(NovaToolExecutor.isUiTool("gallery_control"))
        assertTrue(NovaToolExecutor.isUiTool("shop_batch_add_to_cart"))
        assertTrue(NovaToolExecutor.isUiTool("shop_proceed_to_order"))
        assertTrue(NovaToolExecutor.isUiTool("tap_element"))

        assertFalse(NovaToolExecutor.isUiTool("get_call_logs"))
        assertFalse(NovaToolExecutor.isUiTool("get_alarms_status"))
        assertFalse(NovaToolExecutor.isUiTool("get_battery"))
        assertFalse(NovaToolExecutor.isUiTool("get_weather"))
        assertFalse(NovaToolExecutor.isUiTool("set_volume"))
    }

    @Test
    fun offlineCommandExecutor_splitsCompoundCommandsSafely() {
        assertEquals(
            listOf("flashlight on", "volume 80", "open spotify"),
            OfflineCommandExecutor.splitCompoundCommands("flashlight on and volume 80 then open spotify"),
        )
        assertEquals(
            listOf("alarm status", "call logs"),
            OfflineCommandExecutor.splitCompoundCommands("alarm status; call logs"),
        )
        // Free-text reminders/notes must NOT be split.
        assertEquals(
            listOf("remind me to buy milk and eggs"),
            OfflineCommandExecutor.splitCompoundCommands("remind me to buy milk and eggs"),
        )
        assertEquals(
            listOf("note groceries and snacks"),
            OfflineCommandExecutor.splitCompoundCommands("note groceries and snacks"),
        )
    }

    @Test
    fun systemPrompt_includesNewControllersAndMultiTaskGuidance() {
        val prompt = NovaSystemPrompt.buildForSession(NovaAppSettings(ownerName = "Sachin"))
        assertTrue(prompt.contains("get_call_logs"))
        assertTrue(prompt.contains("get_alarms_status"))
        assertTrue(prompt.contains("instagram_control"))
        assertTrue(prompt.contains("gallery_control"))
        assertTrue(prompt.contains("shop_batch_add_to_cart"))
        assertTrue(prompt.contains("run_multi_task"))
        assertTrue(prompt.contains("Instant warmth & genuine human feeling"))
    }
}
