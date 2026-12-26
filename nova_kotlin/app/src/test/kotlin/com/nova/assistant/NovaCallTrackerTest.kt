package com.nova.assistant

import android.app.Notification
import com.nova.assistant.calls.CallNotificationKind
import com.nova.assistant.calls.CallPhase
import com.nova.assistant.calls.CallTransitionEvent
import com.nova.assistant.calls.NovaCallTracker
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class NovaCallTrackerTest {

    @Test
    fun classifyCallNotification_ignoresOutgoingAndOngoingCalls() {
        assertEquals(
            CallNotificationKind.OUTGOING,
            NovaCallTracker.classifyCallNotification(
                category = Notification.CATEGORY_CALL,
                title = "Mom",
                text = "Calling...",
                actionLabels = listOf("Hang up", "Speaker"),
            ),
        )
        assertEquals(
            CallNotificationKind.ONGOING,
            NovaCallTracker.classifyCallNotification(
                category = Notification.CATEGORY_CALL,
                title = "Friend",
                text = "00:18",
                actionLabels = listOf("Mute", "End"),
            ),
        )
        assertEquals(
            CallNotificationKind.ONGOING,
            NovaCallTracker.classifyCallNotification(
                category = Notification.CATEGORY_CALL,
                title = "Friend",
                text = "Ongoing call",
                callTypeExtra = 2,
                actionLabels = listOf("Hang up"),
            ),
        )
        assertEquals(
            CallNotificationKind.OUTGOING,
            NovaCallTracker.classifyCallNotification(
                category = Notification.CATEGORY_CALL,
                title = "Friend",
                text = "Dialing",
                actionLabels = emptyList(),
            ),
        )
        assertEquals(
            CallNotificationKind.OUTGOING,
            NovaCallTracker.classifyCallNotification(
                category = Notification.CATEGORY_CALL,
                title = "Friend",
                text = "Ringing...",
                actionLabels = listOf("End"),
                isPhoneRinging = false,
            ),
        )
    }

    @Test
    fun classifyCallNotification_acceptsRealIncomingAndMissedCalls() {
        assertEquals(
            CallNotificationKind.INCOMING,
            NovaCallTracker.classifyCallNotification(
                category = Notification.CATEGORY_CALL,
                title = "Rahul",
                text = "Incoming voice call",
                actionLabels = listOf("Decline", "Answer"),
            ),
        )
        assertEquals(
            CallNotificationKind.INCOMING,
            NovaCallTracker.classifyCallNotification(
                category = Notification.CATEGORY_CALL,
                title = "Rahul",
                text = "Mobile",
                callTypeExtra = 1,
                actionLabels = emptyList(),
            ),
        )
        assertEquals(
            CallNotificationKind.INCOMING,
            NovaCallTracker.classifyCallNotification(
                category = Notification.CATEGORY_CALL,
                title = "Rahul",
                text = "+919876543210",
                actionLabels = emptyList(),
                isPhoneRinging = true,
            ),
        )
        assertEquals(
            CallNotificationKind.MISSED,
            NovaCallTracker.classifyCallNotification(
                category = Notification.CATEGORY_MISSED_CALL,
                title = "Missed call",
                text = "Rahul",
            ),
        )
    }

    @Test
    fun classifyTransition_handlesIncomingAnswerMissedAndEnded() {
        assertTrue(
            NovaCallTracker.classifyTransition(CallPhase.IDLE, CallPhase.RINGING, "9876543210", "")
                is CallTransitionEvent.Incoming,
        )
        assertEquals(
            CallTransitionEvent.Answered,
            NovaCallTracker.classifyTransition(CallPhase.RINGING, CallPhase.OFFHOOK, "", "9876543210"),
        )
        assertEquals(
            CallTransitionEvent.Answered,
            NovaCallTracker.classifyTransition(CallPhase.IDLE, CallPhase.OFFHOOK, "", "9876543210"),
        )
        assertTrue(
            NovaCallTracker.classifyTransition(CallPhase.RINGING, CallPhase.IDLE, "", "9876543210")
                is CallTransitionEvent.Missed,
        )
        assertEquals(
            CallTransitionEvent.Ended,
            NovaCallTracker.classifyTransition(CallPhase.OFFHOOK, CallPhase.IDLE, "", "9876543210"),
        )
    }
}
