package com.nova.assistant.ui.components

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.ContentCopy
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.nova.assistant.ui.theme.ShadcnTokens

sealed class MarkdownBlock {
    data class Heading(val level: Int, val text: String) : MarkdownBlock()
    data class Bullet(val text: String) : MarkdownBlock()
    data class CodeBlock(val language: String, val code: String) : MarkdownBlock()
    data class Paragraph(val text: String) : MarkdownBlock()
}

/** Lightweight, zero-dependency markdown parser for chat replies. */
object MarkdownParser {
    fun parseBlocks(raw: String): List<MarkdownBlock> {
        if (raw.isBlank()) return emptyList()
        val blocks = mutableListOf<MarkdownBlock>()
        val lines = raw.replace("\r\n", "\n").split("\n")
        val paraBuf = mutableListOf<String>()
        var inCode = false
        var codeLang = ""
        val codeBuf = mutableListOf<String>()

        fun flushPara() {
            if (paraBuf.isNotEmpty()) {
                blocks.add(MarkdownBlock.Paragraph(paraBuf.joinToString("\n")))
                paraBuf.clear()
            }
        }

        for (line in lines) {
            val trimmed = line.trimStart()
            if (trimmed.startsWith("```")) {
                if (!inCode) {
                    flushPara()
                    inCode = true
                    codeLang = trimmed.removePrefix("```").trim()
                    codeBuf.clear()
                } else {
                    blocks.add(MarkdownBlock.CodeBlock(codeLang, codeBuf.joinToString("\n")))
                    inCode = false
                    codeLang = ""
                    codeBuf.clear()
                }
                continue
            }
            if (inCode) {
                codeBuf.add(line)
                continue
            }
            when {
                trimmed.isEmpty() -> flushPara()
                trimmed.startsWith("### ") -> {
                    flushPara()
                    blocks.add(MarkdownBlock.Heading(3, trimmed.removePrefix("### ").trim()))
                }
                trimmed.startsWith("## ") -> {
                    flushPara()
                    blocks.add(MarkdownBlock.Heading(2, trimmed.removePrefix("## ").trim()))
                }
                trimmed.startsWith("# ") -> {
                    flushPara()
                    blocks.add(MarkdownBlock.Heading(1, trimmed.removePrefix("# ").trim()))
                }
                trimmed.startsWith("- ") || trimmed.startsWith("* ") || trimmed.startsWith("• ") -> {
                    flushPara()
                    blocks.add(MarkdownBlock.Bullet(trimmed.drop(2).trim()))
                }
                else -> paraBuf.add(line)
            }
        }
        if (inCode && codeBuf.isNotEmpty()) {
            blocks.add(MarkdownBlock.CodeBlock(codeLang, codeBuf.joinToString("\n")))
        }
        flushPara()
        return blocks
    }
}

private val inlineRegex = Regex("""(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`)""")

private fun buildInlineAnnotated(text: String, codeBg: Color): AnnotatedString = buildAnnotatedString {
    var cursor = 0
    for (m in inlineRegex.findAll(text)) {
        if (m.range.first > cursor) {
            append(text.substring(cursor, m.range.first))
        }
        val token = m.value
        when {
            token.startsWith("**") && token.endsWith("**") -> {
                withStyle(SpanStyle(fontWeight = FontWeight.SemiBold)) {
                    append(token.substring(2, token.length - 2))
                }
            }
            token.startsWith("*") && token.endsWith("*") -> {
                withStyle(SpanStyle(fontStyle = FontStyle.Italic)) {
                    append(token.substring(1, token.length - 1))
                }
            }
            token.startsWith("`") && token.endsWith("`") -> {
                withStyle(
                    SpanStyle(
                        fontFamily = FontFamily.Monospace,
                        background = codeBg,
                        fontSize = 12.5.sp,
                    ),
                ) {
                    append(" ${token.substring(1, token.length - 1)} ")
                }
            }
            else -> append(token)
        }
        cursor = m.range.last + 1
    }
    if (cursor < text.length) append(text.substring(cursor))
}

@Composable
fun MarkdownMessageView(
    text: String,
    modifier: Modifier = Modifier,
) {
    val clipboard = LocalClipboardManager.current
    val blocks = remember(text) { MarkdownParser.parseBlocks(text) }

    Column(modifier = modifier, verticalArrangement = Arrangement.spacedBy(8.dp)) {
        blocks.forEach { block ->
            when (block) {
                is MarkdownBlock.Heading -> Text(
                    text = buildInlineAnnotated(block.text, ShadcnTokens.Muted),
                    style = MaterialTheme.typography.titleMedium.copy(
                        fontSize = when (block.level) {
                            1 -> 18.sp
                            2 -> 16.sp
                            else -> 14.5.sp
                        },
                        fontWeight = FontWeight.SemiBold,
                    ),
                    color = ShadcnTokens.Foreground,
                )
                is MarkdownBlock.Bullet -> Row(
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Text("•", color = ShadcnTokens.MutedForeground, fontSize = 14.sp)
                    Text(
                        text = buildInlineAnnotated(block.text, ShadcnTokens.Muted),
                        style = MaterialTheme.typography.bodyMedium.copy(lineHeight = 21.sp),
                        color = ShadcnTokens.Foreground,
                        modifier = Modifier.weight(1f),
                    )
                }
                is MarkdownBlock.Paragraph -> Text(
                    text = buildInlineAnnotated(block.text, ShadcnTokens.Muted),
                    style = MaterialTheme.typography.bodyMedium.copy(lineHeight = 22.sp),
                    color = ShadcnTokens.Foreground,
                )
                is MarkdownBlock.CodeBlock -> Surface(
                    color = Color(0xFF0A0D14),
                    shape = RoundedCornerShape(10.dp),
                    border = BorderStroke(1.dp, ShadcnTokens.Border),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Column {
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .background(ShadcnTokens.Muted.copy(alpha = 0.65f))
                                .padding(horizontal = 10.dp, vertical = 6.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.SpaceBetween,
                        ) {
                            Text(
                                text = block.language.ifBlank { "code" },
                                fontSize = 11.sp,
                                fontFamily = FontFamily.Monospace,
                                color = ShadcnTokens.MutedForeground,
                            )
                            Row(
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(4.dp),
                                modifier = Modifier.clickable {
                                    clipboard.setText(AnnotatedString(block.code))
                                },
                            ) {
                                Icon(
                                    Icons.Outlined.ContentCopy,
                                    contentDescription = "Copy code",
                                    tint = ShadcnTokens.MutedForeground,
                                    modifier = Modifier.size(13.dp),
                                )
                                Text("Copy", fontSize = 11.sp, color = ShadcnTokens.MutedForeground)
                            }
                        }
                        Text(
                            text = block.code,
                            fontSize = 12.5.sp,
                            lineHeight = 18.sp,
                            fontFamily = FontFamily.Monospace,
                            color = Color(0xFFE5E7EB),
                            modifier = Modifier
                                .fillMaxWidth()
                                .horizontalScroll(rememberScrollState())
                                .padding(10.dp),
                        )
                    }
                }
            }
        }
        Spacer(modifier = Modifier.height(0.dp))
    }
}
