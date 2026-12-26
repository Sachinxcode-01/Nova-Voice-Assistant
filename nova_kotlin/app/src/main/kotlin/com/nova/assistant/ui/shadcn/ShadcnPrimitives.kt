package com.nova.assistant.ui.shadcn

import androidx.compose.animation.animateColorAsState
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.nova.assistant.ui.theme.ShadcnTokens

enum class ShadcnButtonVariant { Primary, Secondary, Outline, Ghost, Destructive }

/** Flat hairline-bordered card matching shadcn/ui Card primitive. */
@Composable
fun ShadcnCard(
    modifier: Modifier = Modifier,
    backgroundColor: Color = ShadcnTokens.Card,
    borderColor: Color = ShadcnTokens.Border,
    contentPadding: PaddingValues = PaddingValues(16.dp),
    content: @Composable ColumnScope.() -> Unit,
) {
    Surface(
        color = backgroundColor,
        shape = RoundedCornerShape(12.dp),
        border = BorderStroke(1.dp, borderColor),
        modifier = modifier.fillMaxWidth(),
    ) {
        Column(modifier = Modifier.padding(contentPadding), content = content)
    }
}

/** Crisp shadcn/ui Button with Primary, Secondary, Outline, Ghost & Destructive variants. */
@Composable
fun ShadcnButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    variant: ShadcnButtonVariant = ShadcnButtonVariant.Primary,
    enabled: Boolean = true,
    icon: ImageVector? = null,
    heightDp: Int = 44,
) {
    val bg = when (variant) {
        ShadcnButtonVariant.Primary -> ShadcnTokens.Primary
        ShadcnButtonVariant.Secondary -> ShadcnTokens.Muted
        ShadcnButtonVariant.Outline -> Color.Transparent
        ShadcnButtonVariant.Ghost -> Color.Transparent
        ShadcnButtonVariant.Destructive -> ShadcnTokens.Destructive
    }
    val fg = when (variant) {
        ShadcnButtonVariant.Primary -> ShadcnTokens.PrimaryForeground
        ShadcnButtonVariant.Secondary -> ShadcnTokens.Foreground
        ShadcnButtonVariant.Outline -> ShadcnTokens.Foreground
        ShadcnButtonVariant.Ghost -> ShadcnTokens.MutedForeground
        ShadcnButtonVariant.Destructive -> Color.White
    }
    val border = when (variant) {
        ShadcnButtonVariant.Outline -> BorderStroke(1.dp, ShadcnTokens.Border)
        ShadcnButtonVariant.Secondary -> BorderStroke(1.dp, ShadcnTokens.Border)
        else -> null
    }
    val alpha = if (enabled) 1f else 0.45f

    Surface(
        onClick = onClick,
        enabled = enabled,
        color = bg.copy(alpha = if (bg == Color.Transparent) 0f else alpha),
        contentColor = fg.copy(alpha = alpha),
        shape = RoundedCornerShape(10.dp),
        border = border,
        modifier = modifier.height(heightDp.dp),
    ) {
        Row(
            modifier = Modifier.padding(horizontal = 14.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.Center,
        ) {
            if (icon != null) {
                Icon(
                    imageVector = icon,
                    contentDescription = null,
                    modifier = Modifier.size(16.dp),
                    tint = fg.copy(alpha = alpha),
                )
                Spacer(modifier = Modifier.width(7.dp))
            }
            Text(
                text = text,
                fontSize = 13.5.sp,
                fontWeight = FontWeight.Medium,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
        }
    }
}

/** shadcn/ui FieldGroup-style labeled input with hairline border and crisp focus ring. */
@Composable
fun ShadcnInput(
    value: String,
    onValueChange: (String) -> Unit,
    label: String? = null,
    placeholder: String = "",
    helperText: String? = null,
    isPassword: Boolean = false,
    singleLine: Boolean = true,
    minLines: Int = 1,
    modifier: Modifier = Modifier,
) {
    var focused by remember { mutableStateOf(false) }
    val borderColor by animateColorAsState(
        targetValue = if (focused) ShadcnTokens.Foreground.copy(alpha = 0.72f) else ShadcnTokens.Border,
        label = "inputBorder",
    )

    Column(modifier = modifier.fillMaxWidth()) {
        if (!label.isNullOrBlank()) {
            Text(
                text = label,
                fontSize = 12.5.sp,
                fontWeight = FontWeight.Medium,
                color = ShadcnTokens.Foreground,
                modifier = Modifier.padding(bottom = 6.dp),
            )
        }
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(10.dp))
                .background(ShadcnTokens.Background)
                .border(1.dp, borderColor, RoundedCornerShape(10.dp))
                .padding(horizontal = 12.dp, vertical = 11.dp),
        ) {
            if (value.isEmpty()) {
                Text(
                    text = placeholder,
                    fontSize = 13.5.sp,
                    color = ShadcnTokens.MutedForeground.copy(alpha = 0.7f),
                )
            }
            BasicTextField(
                value = value,
                onValueChange = onValueChange,
                singleLine = singleLine,
                minLines = minLines,
                cursorBrush = SolidColor(ShadcnTokens.Foreground),
                visualTransformation = if (isPassword) PasswordVisualTransformation() else VisualTransformation.None,
                textStyle = TextStyle(
                    fontFamily = FontFamily.SansSerif,
                    fontSize = 13.5.sp,
                    color = ShadcnTokens.Foreground,
                ),
                modifier = Modifier
                    .fillMaxWidth()
                    .onFocusChanged { focused = it.isFocused },
            )
        }
        if (!helperText.isNullOrBlank()) {
            Text(
                text = helperText,
                fontSize = 11.sp,
                color = ShadcnTokens.MutedForeground,
                modifier = Modifier.padding(top = 5.dp),
            )
        }
    }
}

/** Crisp pill Badge matching shadcn/ui Badge variants. */
@Composable
fun ShadcnBadge(
    text: String,
    tone: Color = ShadcnTokens.MutedForeground,
    filled: Boolean = false,
    modifier: Modifier = Modifier,
) {
    Surface(
        color = if (filled) tone.copy(alpha = 0.14f) else ShadcnTokens.Muted,
        shape = RoundedCornerShape(999.dp),
        border = BorderStroke(1.dp, if (filled) tone.copy(alpha = 0.35f) else ShadcnTokens.Border),
        modifier = modifier,
    ) {
        Text(
            text = text,
            fontSize = 11.sp,
            fontWeight = FontWeight.Medium,
            color = if (filled) tone else ShadcnTokens.Foreground,
            modifier = Modifier.padding(horizontal = 9.dp, vertical = 3.dp),
            maxLines = 1,
        )
    }
}

/** shadcn/ui Dashboard KPI Stat Tile. */
@Composable
fun ShadcnStatTile(
    label: String,
    value: String,
    subtext: String? = null,
    valueColor: Color = ShadcnTokens.Foreground,
    modifier: Modifier = Modifier,
) {
    ShadcnCard(
        modifier = modifier,
        contentPadding = PaddingValues(12.dp),
    ) {
        Text(
            text = label,
            fontSize = 11.sp,
            color = ShadcnTokens.MutedForeground,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
        Spacer(modifier = Modifier.height(6.dp))
        Text(
            text = value,
            fontSize = 20.sp,
            fontWeight = FontWeight.SemiBold,
            color = valueColor,
            maxLines = 1,
        )
        if (!subtext.isNullOrBlank()) {
            Spacer(modifier = Modifier.height(2.dp))
            Text(
                text = subtext,
                fontSize = 10.5.sp,
                color = ShadcnTokens.MutedForeground,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
        }
    }
}

/** shadcn/ui TabsList / ToggleGroup segmented selector. */
@Composable
fun ShadcnSegmentedTabs(
    items: List<String>,
    selectedIndex: Int,
    onSelect: (Int) -> Unit,
    modifier: Modifier = Modifier,
    scrollable: Boolean = false,
) {
    val rowMod = if (scrollable) {
        modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(10.dp))
            .background(ShadcnTokens.Muted)
            .border(1.dp, ShadcnTokens.Border, RoundedCornerShape(10.dp))
            .horizontalScroll(rememberScrollState())
            .padding(3.dp)
    } else {
        modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(10.dp))
            .background(ShadcnTokens.Muted)
            .border(1.dp, ShadcnTokens.Border, RoundedCornerShape(10.dp))
            .padding(3.dp)
    }

    Row(modifier = rowMod, horizontalArrangement = Arrangement.spacedBy(3.dp)) {
        items.forEachIndexed { idx, label ->
            val selected = idx == selectedIndex
            val bg by animateColorAsState(
                targetValue = if (selected) ShadcnTokens.Background else Color.Transparent,
                label = "segBg",
            )
            val fg by animateColorAsState(
                targetValue = if (selected) ShadcnTokens.Foreground else ShadcnTokens.MutedForeground,
                label = "segFg",
            )
            Box(
                contentAlignment = Alignment.Center,
                modifier = (if (scrollable) Modifier else Modifier.weight(1f))
                    .clip(RoundedCornerShape(7.dp))
                    .background(bg)
                    .clickable { onSelect(idx) }
                    .padding(horizontal = 12.dp, vertical = 8.dp),
            ) {
                Text(
                    text = label,
                    fontSize = 12.sp,
                    fontWeight = if (selected) FontWeight.Medium else FontWeight.Normal,
                    color = fg,
                    maxLines = 1,
                )
            }
        }
    }
}

/** shadcn/ui Section Header with title, description & optional divider. */
@Composable
fun ShadcnSectionHeader(
    title: String,
    description: String? = null,
    showDivider: Boolean = false,
    trailing: (@Composable () -> Unit)? = null,
) {
    Column(modifier = Modifier.fillMaxWidth()) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Text(text = title, style = MaterialTheme.typography.titleMedium)
                if (!description.isNullOrBlank()) {
                    Text(
                        text = description,
                        style = MaterialTheme.typography.bodySmall,
                        modifier = Modifier.padding(top = 2.dp),
                    )
                }
            }
            trailing?.invoke()
        }
        if (showDivider) {
            HorizontalDivider(
                color = ShadcnTokens.Border,
                modifier = Modifier.padding(top = 12.dp),
            )
        }
    }
}

/** Clean shadcn/ui Settings Toggle Row. */
@Composable
fun ShadcnToggleRow(
    title: String,
    description: String,
    checked: Boolean,
    onCheckedChange: (Boolean) -> Unit,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.SpaceBetween,
    ) {
        Column(modifier = Modifier.weight(1f).padding(end = 12.dp)) {
            Text(title, fontSize = 13.5.sp, fontWeight = FontWeight.Medium, color = ShadcnTokens.Foreground)
            Text(description, fontSize = 12.sp, color = ShadcnTokens.MutedForeground)
        }
        Switch(
            checked = checked,
            onCheckedChange = onCheckedChange,
            colors = SwitchDefaults.colors(
                checkedThumbColor = ShadcnTokens.Background,
                checkedTrackColor = ShadcnTokens.Foreground,
                uncheckedThumbColor = ShadcnTokens.MutedForeground,
                uncheckedTrackColor = ShadcnTokens.Muted,
                uncheckedBorderColor = ShadcnTokens.Border,
            ),
        )
    }
}
