package com.nova.assistant.safety

import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.withTimeoutOrNull

data class GuardrailPrompt(
    val id: String,
    val action: String,
    val packageName: String,
    val targetText: String,
    val reason: String,
)

/**
 * Financial & destructive-action safety guardrail.
 * Inspects active package names and target node text before clicks or text input,
 * pausing execution until the user explicitly confirms or denies on the Nova overlay
 * or via voice command.
 */
object SafetyGuardrail {
    private val sensitiveActionRegex = Regex(
        "(?i).*(pay|send money|transfer|delete|uninstall|factory reset|buy now|place order|confirm order|proceed to buy|proceed to pay|checkout|complete order).*",
    )

    private val bankingPackages = setOf(
        "com.google.android.apps.nbu.paisa.user", // Google Pay (India)
        "com.phonepe.app",
        "net.one97.paytm",
        "in.org.npci.upiapp",                     // BHIM UPI
        "com.dreamplug.androidapp",               // CRED
        "in.amazon.mShop.android.shopping",       // Amazon Pay
        "com.sbi.lotusintouch",                   // YONO SBI
        "com.snapwork.hdfc",                      // HDFC Bank
        "com.csam.icici.bank.imobile",            // ICICI iMobile
        "com.axis.mobile",
        "com.msf.kbank.mobile",                   // Kotak
        "com.paypal.android.p2pmobile",
    )

    private val bankingPackageKeywords = listOf("upi", "bank", "wallet", "paisa", "paytm", "phonepe", "gpay")

    private val _pending = MutableStateFlow<GuardrailPrompt?>(null)
    val pending: StateFlow<GuardrailPrompt?> = _pending.asStateFlow()

    @Volatile
    private var activeDeferred: CompletableDeferred<Boolean>? = null

    fun riskReason(packageName: String, targetText: String): String? {
        val pkgLower = packageName.lowercase()
        val isBankApp = pkgLower in bankingPackages || bankingPackageKeywords.any { pkgLower.contains(it) }
        if (isBankApp) {
            return "Active app is a banking/UPI/wallet app ($packageName)."
        }
        if (targetText.isNotBlank() && sensitiveActionRegex.containsMatchIn(targetText)) {
            return "Action text matches sensitive pattern: \"$targetText\""
        }
        return null
    }

    /**
     * Returns true if allowed to proceed (immediately for benign actions, or after
     * explicit user confirmation for flagged financial/destructive actions).
     */
    suspend fun requireApprovalIfSensitive(
        action: String,
        packageName: String,
        targetText: String,
        timeoutMs: Long = 45_000L,
    ): Boolean {
        val reason = riskReason(packageName, targetText) ?: return true

        // Cancel any stale pending request.
        activeDeferred?.complete(false)
        val deferred = CompletableDeferred<Boolean>()
        activeDeferred = deferred
        val prompt = GuardrailPrompt(
            id = System.currentTimeMillis().toString(),
            action = action,
            packageName = packageName,
            targetText = targetText,
            reason = reason,
        )
        _pending.value = prompt

        return try {
            withTimeoutOrNull(timeoutMs) { deferred.await() } ?: false
        } finally {
            if (_pending.value?.id == prompt.id) {
                _pending.value = null
                activeDeferred = null
            }
        }
    }

    fun confirm() {
        activeDeferred?.complete(true)
    }

    fun deny() {
        activeDeferred?.complete(false)
    }
}
