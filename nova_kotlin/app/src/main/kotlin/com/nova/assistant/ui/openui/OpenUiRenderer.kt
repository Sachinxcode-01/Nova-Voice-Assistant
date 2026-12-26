package com.nova.assistant.ui.openui

import androidx.compose.animation.animateContentSize
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.nova.assistant.ui.shadcn.ShadcnBadge
import com.nova.assistant.ui.shadcn.ShadcnButton
import com.nova.assistant.ui.shadcn.ShadcnButtonVariant
import com.nova.assistant.ui.shadcn.ShadcnCard
import com.nova.assistant.ui.theme.ShadcnTokens
import org.json.JSONObject

data class OpenUiCardSpec(
    val title: String,
    val components: List<JSONObject>,
)

data class ParsedAssistantMessage(
    val prose: String,
    val card: OpenUiCardSpec?,
)

/**
 * Parses fenced ```openui JSON blocks and renders them with flat shadcn/ui primitives.
 */
object OpenUiParser {
    private val blockRegex = Regex("```openui\\s*([\\s\\S]*?)```", RegexOption.IGNORE_CASE)

    fun parse(raw: String): ParsedAssistantMessage {
        val match = blockRegex.find(raw) ?: return ParsedAssistantMessage(raw.trim(), null)
        val prose = raw.replace(match.value, "").trim()
        val jsonText = match.groupValues[1].trim()
        val card = try {
            val obj = JSONObject(jsonText)
            val arr = obj.optJSONArray("components")
            val comps = buildList {
                if (arr != null) {
                    for (i in 0 until arr.length()) {
                        arr.optJSONObject(i)?.let(::add)
                    }
                }
            }
            OpenUiCardSpec(title = obj.optString("title", "Nova Card"), components = comps)
        } catch (_: Exception) {
            null
        }
        return ParsedAssistantMessage(prose = prose, card = card)
    }
}

@Composable
fun OpenUiCardView(
    spec: OpenUiCardSpec,
    accent: Color,
    modifier: Modifier = Modifier,
    onAction: (action: String, value: String) -> Unit,
) {
    ShadcnCard(modifier = modifier.animateContentSize()) {
        Text(
            text = spec.title,
            color = ShadcnTokens.Foreground,
            fontSize = 14.sp,
            fontWeight = FontWeight.SemiBold,
        )
        HorizontalDivider(color = ShadcnTokens.Border, modifier = Modifier.padding(vertical = 10.dp))

        spec.components.forEach { comp ->
            when (comp.optString("type").lowercase()) {
                "metric" -> {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(vertical = 4.dp),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(comp.optString("label"), fontSize = 13.sp, color = ShadcnTokens.MutedForeground)
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                            Text(comp.optString("value"), fontSize = 14.5.sp, fontWeight = FontWeight.SemiBold, color = ShadcnTokens.Foreground)
                            val delta = comp.optString("delta")
                            if (delta.isNotBlank()) {
                                ShadcnBadge(text = delta, tone = ShadcnTokens.Success, filled = true)
                            }
                        }
                    }
                }
                "badge" -> {
                    val toneColor = when (comp.optString("tone").lowercase()) {
                        "success" -> ShadcnTokens.Success
                        "warning" -> ShadcnTokens.Warning
                        else -> accent
                    }
                    ShadcnBadge(
                        text = comp.optString("label"),
                        tone = toneColor,
                        filled = true,
                        modifier = Modifier.padding(vertical = 4.dp),
                    )
                }
                "list" -> {
                    val items = comp.optJSONArray("items")
                    if (items != null) {
                        Column(modifier = Modifier.padding(vertical = 3.dp)) {
                            for (i in 0 until items.length()) {
                                Text(
                                    text = "• ${items.optString(i)}",
                                    fontSize = 13.sp,
                                    lineHeight = 19.sp,
                                    color = ShadcnTokens.Foreground.copy(alpha = 0.9f),
                                    modifier = Modifier.padding(vertical = 2.dp),
                                )
                            }
                        }
                    }
                }
                "callout" -> {
                    val toneColor = when (comp.optString("tone").lowercase()) {
                        "warning" -> ShadcnTokens.Warning
                        "success" -> ShadcnTokens.Success
                        else -> ShadcnTokens.Foreground
                    }
                    Surface(
                        color = ShadcnTokens.Muted,
                        shape = RoundedCornerShape(8.dp),
                        border = BorderStroke(1.dp, ShadcnTokens.Border),
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(vertical = 4.dp),
                    ) {
                        Column(modifier = Modifier.padding(11.dp)) {
                            val title = comp.optString("title")
                            if (title.isNotBlank()) {
                                Text(title, fontSize = 12.sp, fontWeight = FontWeight.SemiBold, color = toneColor)
                                Spacer(modifier = Modifier.height(2.dp))
                            }
                            Text(comp.optString("body"), fontSize = 12.sp, color = ShadcnTokens.MutedForeground)
                        }
                    }
                }
                "action" -> {
                    ShadcnButton(
                        text = comp.optString("label", "Run"),
                        variant = ShadcnButtonVariant.Outline,
                        heightDp = 38,
                        onClick = { onAction(comp.optString("action"), comp.optString("value")) },
                        modifier = Modifier.padding(top = 6.dp),
                    )
                }
                "divider" -> {
                    HorizontalDivider(
                        color = ShadcnTokens.Border,
                        modifier = Modifier.padding(vertical = 8.dp),
                    )
                }
            }
        }
    }
}
