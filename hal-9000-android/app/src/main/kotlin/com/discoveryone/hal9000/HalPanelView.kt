package com.discoveryone.hal9000

import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.LinearGradient
import android.graphics.Paint
import android.graphics.RadialGradient
import android.graphics.RectF
import android.graphics.Shader
import android.graphics.Typeface
import android.os.Handler
import android.os.Looper
import android.util.AttributeSet
import android.view.View
import kotlin.math.PI
import kotlin.math.min
import kotlin.math.sin

enum class HalVisualState {
    IDLE, LISTENING, THINKING, SPEAKING, ERROR
}

/**
 * Movie-accurate 2001: A Space Odyssey rectangular brushed-aluminum HAL 9000 faceplate.
 * Used identically in BOTH the full-screen home view AND the true OS floating overlay!
 */
class HalPanelView @JvmOverloads constructor(
    context: Context,
    attrs: AttributeSet? = null
) : View(context, attrs) {

    private var state: HalVisualState = HalVisualState.IDLE
    private var targetRms = 0f
    private var smoothRms = 0f
    private var statusOverride: String? = null
    private val paint = Paint(Paint.ANTI_ALIAS_FLAG)
    private val textPaint = Paint(Paint.ANTI_ALIAS_FLAG)
    private val handler = Handler(Looper.getMainLooper())
    private var startTimeMs = System.currentTimeMillis()
    private var animating = false

    private val frameTick = object : Runnable {
        override fun run() {
            if (!animating) return
            smoothRms += (targetRms - smoothRms) * 0.32f
            invalidate()
            handler.postDelayed(this, 42L) // ~24 FPS smooth & battery-friendly
        }
    }

    fun setHalState(newState: HalVisualState, customStatus: String? = null) {
        state = newState
        statusOverride = customStatus
        postInvalidate()
    }

    fun setRms(rms: Float) {
        targetRms = rms.coerceIn(0f, 1f)
    }

    override fun onAttachedToWindow() {
        super.onAttachedToWindow()
        animating = true
        handler.post(frameTick)
    }

    override fun onDetachedFromWindow() {
        animating = false
        handler.removeCallbacks(frameTick)
        super.onDetachedFromWindow()
    }

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        val w = width.toFloat()
        val h = height.toFloat()
        if (w <= 4f || h <= 4f) return

        val t = (System.currentTimeMillis() - startTimeMs) / 1000.0
        val pad = w * 0.036f
        val innerPad = w * 0.062f

        // 1. Brushed aluminum outer machined frame
        paint.style = Paint.Style.FILL
        paint.shader = LinearGradient(
            0f, 0f, w, h,
            intArrayOf(
                Color.parseColor("#D4D9E0"),
                Color.parseColor("#838B96"),
                Color.parseColor("#4D545E"),
                Color.parseColor("#A7AFB9"),
                Color.parseColor("#636B75")
            ),
            floatArrayOf(0f, 0.28f, 0.56f, 0.84f, 1f),
            Shader.TileMode.CLAMP
        )
        canvas.drawRoundRect(RectF(0f, 0f, w, h), w * 0.045f, w * 0.045f, paint)
        paint.shader = null

        // Dark recessed inner chassis
        paint.color = Color.parseColor("#13151A")
        canvas.drawRoundRect(RectF(pad, pad, w - pad, h - pad), w * 0.03f, w * 0.03f, paint)

        // 2. Glossy jet-black upper faceplate
        val dividerY = h * 0.715f
        val upperRect = RectF(innerPad, innerPad, w - innerPad, dividerY)
        paint.shader = LinearGradient(
            upperRect.left, upperRect.top, upperRect.right, upperRect.bottom,
            Color.parseColor("#14171D"), Color.parseColor("#050608"), Shader.TileMode.CLAMP
        )
        canvas.drawRect(upperRect, paint)
        paint.shader = null

        // 3. Canonical Split-Box "HAL | 9000" Nameplate
        val badgeW = w * 0.50f
        val badgeH = h * 0.048f
        val badgeL = (w - badgeW) / 2f
        val badgeT = h * 0.072f
        val midX = badgeL + badgeW / 2f

        paint.color = Color.parseColor("#1E5AA8") // HAL Blue
        canvas.drawRect(badgeL, badgeT, midX, badgeT + badgeH, paint)
        paint.color = Color.parseColor("#08090C") // Deep Black
        canvas.drawRect(midX, badgeT, badgeL + badgeW, badgeT + badgeH, paint)

        paint.style = Paint.Style.STROKE
        paint.strokeWidth = (w * 0.006f).coerceAtLeast(1.5f)
        paint.color = Color.parseColor("#D5DBE3")
        canvas.drawRect(badgeL, badgeT, badgeL + badgeW, badgeT + badgeH, paint)
        paint.style = Paint.Style.FILL

        textPaint.color = Color.WHITE
        textPaint.typeface = Typeface.create(Typeface.SANS_SERIF, Typeface.BOLD)
        textPaint.textAlign = Paint.Align.CENTER
        textPaint.textSize = badgeH * 0.56f
        val textY = badgeT + badgeH * 0.68f
        canvas.drawText("H A L", badgeL + badgeW * 0.25f, textY, textPaint)
        canvas.drawText("9000", badgeL + badgeW * 0.75f, textY, textPaint)

        // 4. Concentric Fisheye Nikkor 8mm f/8 Optical Lens
        val cx = w / 2f
        val cy = h * 0.435f
        val outerR = min(w * 0.35f, (dividerY - (badgeT + badgeH)) * 0.41f)

        // Brushed aluminum lens ring
        paint.shader = LinearGradient(
            cx - outerR, cy - outerR, cx + outerR, cy + outerR,
            intArrayOf(
                Color.parseColor("#E3E7ED"),
                Color.parseColor("#7D8590"),
                Color.parseColor("#313740"),
                Color.parseColor("#ACB4BE")
            ),
            null, Shader.TileMode.CLAMP
        )
        canvas.drawCircle(cx, cy, outerR, paint)
        paint.shader = null

        val innerRingR = outerR * 0.88f
        paint.color = Color.parseColor("#060609")
        canvas.drawCircle(cx, cy, innerRingR, paint)

        var intensity = 0.66f + 0.08f * sin(t * 1.2).toFloat()
        when (state) {
            HalVisualState.SPEAKING -> intensity = (0.76f + smoothRms * 1.1f).coerceAtMost(1.25f)
            HalVisualState.LISTENING -> intensity = (0.86f + smoothRms * 0.65f + 0.12f * sin(t * 6.0).toFloat()).coerceAtMost(1.25f)
            HalVisualState.THINKING -> intensity = 0.72f + 0.16f * sin(t * 3.4).toFloat()
            HalVisualState.ERROR -> intensity = 0.42f
            HalVisualState.IDLE -> {}
        }

        val lensR = outerR * 0.81f
        val glowR = (lensR * (0.87f + smoothRms * 0.16f)).coerceAtLeast(4f)
        val alphaFull = (intensity.coerceIn(0.2f, 1f) * 255).toInt()
        val alphaMid = ((intensity * 0.88f).coerceIn(0.2f, 1f) * 255).toInt()
        val alphaEdge = ((intensity * 0.72f).coerceIn(0.15f, 1f) * 255).toInt()

        paint.shader = RadialGradient(
            cx, cy, glowR,
            intArrayOf(
                Color.argb(alphaFull, 255, 250, 202),
                Color.argb(alphaFull, 255, 214, 70),
                Color.argb(alphaMid, 255, 58, 26),
                Color.argb(alphaMid, 182, 10, 18),
                Color.argb(alphaEdge, 68, 0, 5),
                Color.rgb(5, 5, 8)
            ),
            floatArrayOf(0.0f, 0.14f, 0.30f, 0.60f, 0.86f, 1.0f),
            Shader.TileMode.CLAMP
        )
        canvas.drawCircle(cx, cy, lensR, paint)
        paint.shader = null

        // Curved specular glass highlights
        paint.style = Paint.Style.STROKE
        paint.strokeCap = Paint.Cap.ROUND
        paint.strokeWidth = (outerR * 0.048f).coerceAtLeast(2f)
        paint.color = Color.argb(66, 255, 255, 255)
        val specR = lensR * 0.68f
        canvas.drawArc(RectF(cx - specR, cy - specR, cx + specR, cy + specR), -136f, 68f, false, paint)

        // State ring around lens barrel
        if (state == HalVisualState.LISTENING) {
            paint.color = Color.argb(220, 110, 232, 255)
            paint.strokeWidth = (outerR * 0.04f).coerceAtLeast(2.5f)
            canvas.drawCircle(cx, cy, innerRingR * 0.96f, paint)
        } else if (state == HalVisualState.THINKING) {
            paint.color = Color.argb(210, 255, 216, 77)
            paint.strokeWidth = (outerR * 0.04f).coerceAtLeast(2.5f)
            val sweepStart = ((t * 140.0) % 360.0).toFloat()
            canvas.drawArc(
                RectF(cx - innerRingR * 0.95f, cy - innerRingR * 0.95f, cx + innerRingR * 0.95f, cy + innerRingR * 0.95f),
                sweepStart, 110f, false, paint
            )
        }
        paint.style = Paint.Style.FILL

        // Horizontal brushed aluminum bar
        paint.color = Color.parseColor("#8A929C")
        canvas.drawRect(innerPad, dividerY, w - innerPad, dividerY + h * 0.01f, paint)

        // 5. Perforated brushed-aluminum lower speaker grille
        val grilleTop = dividerY + h * 0.014f
        val grilleBot = h - innerPad
        paint.shader = LinearGradient(
            innerPad, grilleTop, w - innerPad, grilleBot,
            intArrayOf(Color.parseColor("#B6BCC4"), Color.parseColor("#737A84"), Color.parseColor("#9DA5AF")),
            null, Shader.TileMode.CLAMP
        )
        canvas.drawRect(innerPad, grilleTop, w - innerPad, grilleBot, paint)
        paint.shader = null

        // Acoustic dot matrix
        paint.color = Color.parseColor("#17191E")
        val step = (w * 0.042f).coerceAtLeast(6f)
        val dotR = step * 0.21f
        var rowIdx = 0
        var y = grilleTop + step * 0.8f
        while (y < grilleBot - step * 1.4f) {
            val offset = if (rowIdx % 2 == 0) 0f else step * 0.5f
            var x = innerPad + step * 0.8f + offset
            while (x < w - innerPad - step * 0.6f) {
                canvas.drawCircle(x, y, dotR, paint)
                x += step
            }
            y += step * 0.9f
            rowIdx++
        }

        // 6. Status strip at bottom of speaker grille
        val barH = (h * 0.048f).coerceAtLeast(20f)
        val barT = grilleBot - barH - h * 0.012f
        val barRect = RectF(innerPad + w * 0.03f, barT, w - innerPad - w * 0.03f, barT + barH)

        paint.color = when (state) {
            HalVisualState.LISTENING -> Color.argb(238, 186, 18, 24)
            HalVisualState.THINKING -> Color.argb(225, 118, 86, 12)
            HalVisualState.SPEAKING -> Color.argb(225, 22, 68, 128)
            else -> Color.argb(218, 9, 11, 16)
        }
        canvas.drawRect(barRect, paint)

        paint.style = Paint.Style.STROKE
        paint.strokeWidth = 1.5f
        paint.color = if (state == HalVisualState.LISTENING) Color.parseColor("#FFD84D") else Color.argb(90, 255, 255, 255)
        canvas.drawRect(barRect, paint)
        paint.style = Paint.Style.FILL

        val label = statusOverride ?: when (state) {
            HalVisualState.LISTENING -> "● LISTENING — TAP TO SEND"
            HalVisualState.THINKING -> "PROCESSING..."
            HalVisualState.SPEAKING -> "HAL 9000 · SPEAKING"
            HalVisualState.ERROR -> "LINK CHECK NEEDED"
            HalVisualState.IDLE -> "TAP RED EYE TO TALK"
        }
        textPaint.typeface = Typeface.MONOSPACE
        textPaint.color = Color.WHITE
        textPaint.textSize = (barH * 0.46f).coerceIn(8f, 26f)
        canvas.drawText(label, w / 2f, barT + barH * 0.68f, textPaint)
    }
}
