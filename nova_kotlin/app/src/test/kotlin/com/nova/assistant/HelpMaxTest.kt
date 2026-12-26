package com.nova.assistant

import android.os.BatteryManager
import com.nova.assistant.safety.BatterySnapshot
import com.nova.assistant.safety.HelpMaxManager
import com.nova.assistant.safety.LocationSnapshot
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

class HelpMaxTest {

    @Before
    fun setUp() {
        HelpMaxManager.resetCooldownsForTest()
    }

    @Test
    fun matchesTrigger_caseInsensitiveAndWordBounded() {
        assertTrue(HelpMaxManager.matchesTrigger("Help Nova", "Help Nova"))
        assertTrue(HelpMaxManager.matchesTrigger("please help   nova now!", "Help Nova"))
        assertTrue(HelpMaxManager.matchesTrigger("HEY, HELP NOVA.", "Help Nova"))
        assertFalse(HelpMaxManager.matchesTrigger("HelpNova", "Help Nova"))
        assertFalse(HelpMaxManager.matchesTrigger("Help", "Help Nova"))
        assertFalse(HelpMaxManager.matchesTrigger("", "Help Nova"))
        assertFalse(HelpMaxManager.matchesTrigger("Help Nova", "   "))
    }

    @Test
    fun normalizeAndValidateSender_filtersInvalidOrAlphanumeric() {
        assertEquals("+919876543210", HelpMaxManager.normalizePhone(" +91 98765-43210 "))
        assertEquals("9876543210", HelpMaxManager.normalizePhone("(987) 654-3210"))
        assertTrue(HelpMaxManager.isDialableSender("+919876543210"))
        assertTrue(HelpMaxManager.isDialableSender("987654"))
        assertFalse(HelpMaxManager.isDialableSender("VM-HDFCBK"))
        assertFalse(HelpMaxManager.isDialableSender("12345"))
        assertFalse(HelpMaxManager.isDialableSender(""))
    }

    @Test
    fun isSenderTrusted_respectsEmptyAndPopulatedAllowlists() {
        assertTrue(HelpMaxManager.isSenderTrusted("+919876543210", ""))
        assertFalse(HelpMaxManager.isSenderTrusted("HDFCBK", ""))

        val allowlist = "+919876543210, 9123456789"
        assertTrue(HelpMaxManager.isSenderTrusted("9876543210", allowlist))
        assertTrue(HelpMaxManager.isSenderTrusted("+91 91234 56789", allowlist))
        assertFalse(HelpMaxManager.isSenderTrusted("+919999999999", allowlist))
    }

    @Test
    fun shouldProcessNow_rateLimitsPerSenderWithinCooldown() {
        assertTrue(HelpMaxManager.shouldProcessNow("+919876543210", nowMs = 1_000L, cooldownMs = 60_000L))
        assertFalse(HelpMaxManager.shouldProcessNow("9876543210", nowMs = 30_000L, cooldownMs = 60_000L))
        assertTrue(HelpMaxManager.shouldProcessNow("+919811111111", nowMs = 30_000L, cooldownMs = 60_000L))
        assertTrue(HelpMaxManager.shouldProcessNow("+919876543210", nowMs = 61_001L, cooldownMs = 60_000L))
    }

    @Test
    fun formatReplyMessage_includesBatteryHealthLocationAndMapLink() {
        val battery = BatterySnapshot(
            percent = 42,
            healthLabel = HelpMaxManager.batteryHealthLabel(BatteryManager.BATTERY_HEALTH_GOOD),
            chargingLabel = "Discharging",
            tempCelsius = 33.5,
        )
        val location = LocationSnapshot(
            latitude = 18.52043,
            longitude = 73.856744,
            accuracyMeters = 12.4f,
            source = "Live GPS",
            ageSeconds = 5L,
        )
        val text = HelpMaxManager.formatReplyMessage(
            battery = battery,
            location = location,
            triggerPhrase = "Help Nova",
            timestamp = "26 Dec 2026, 08:45:00",
            address = "FC Road, Shivajinagar, Pune",
            ringerMode = "Silent",
        )
        assertTrue(text.contains("HELP NOVA ALERT"))
        assertTrue(text.contains("42% (Discharging, Health: Good, 33.5C)"))
        assertTrue(text.contains("Ringer: Silent"))
        assertTrue(text.contains("18.520430, 73.856744"))
        assertTrue(text.contains("Address: FC Road, Shivajinagar, Pune"))
        assertTrue(text.contains("https://www.google.com/maps/search/?api=1&query=18.520430,73.856744"))
        assertTrue(text.contains("https://www.google.com/maps/dir/?api=1&destination=18.520430,73.856744"))
        assertTrue(text.contains("Live GPS ±12m (5s ago)"))
        assertTrue(text.contains("Date & Time: 26 Dec 2026, 08:45:00"))
    }

    @Test
    fun formatReplyMessage_handlesUnavailableLocation() {
        val battery = BatterySnapshot(
            percent = 15,
            healthLabel = HelpMaxManager.batteryHealthLabel(BatteryManager.BATTERY_HEALTH_OVERHEAT),
            chargingLabel = "Charging USB",
            tempCelsius = null,
        )
        val text = HelpMaxManager.formatReplyMessage(battery, null, "Help Nova", "26 Dec 2026, 08:45:00")
        assertTrue(text.contains("15% (Charging USB, Health: Overheat)"))
        assertTrue(text.contains("Location: Unavailable"))
    }

    @Test
    fun pickCachedAddress_returnsAddressOnlyWhenNearby() {
        val nearby = HelpMaxManager.pickCachedAddress(
            curLat = 15.391953,
            curLng = 75.624567,
            cachedLat = 15.392500, // ~60m away
            cachedLng = 75.624567,
            cachedAddress = "Main Rd, Gadag",
        )
        assertEquals("Main Rd, Gadag", nearby)

        val far = HelpMaxManager.pickCachedAddress(
            curLat = 15.391953,
            curLng = 75.624567,
            cachedLat = 15.400000, // ~900m away
            cachedLng = 75.624567,
            cachedAddress = "Main Rd, Gadag",
        )
        assertEquals(null, far)
        assertEquals(null, HelpMaxManager.pickCachedAddress(15.39, 75.62, 15.39, 75.62, "   "))
    }

    @Test
    fun formatAddressParts_stripsUnnamedRoadAndPlusCodes() {
        val cleaned = HelpMaxManager.formatAddressParts(
            fullLine = "9JVM+PQ5, Unnamed Road, Mulgund Naka, Gadag, Karnataka 582103, India",
            thoroughfare = "Unnamed Road",
            subLocality = "Mulgund Naka",
            locality = "Gadag",
            adminArea = "Karnataka",
            postalCode = "582103",
        )
        assertEquals("Mulgund Naka, Gadag, Karnataka 582103, India", cleaned)

        val fallback = HelpMaxManager.formatAddressParts(
            fullLine = "Unnamed Road",
            featureName = "9JVM+PQ5",
            locality = "Gadag",
            adminArea = "Karnataka",
            postalCode = "582103",
        )
        assertEquals("Gadag, Karnataka, 582103", fallback)
    }
}
