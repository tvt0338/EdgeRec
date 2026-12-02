package com.edgerec.app.ai

import kotlin.math.exp
import kotlin.math.ln
import kotlin.math.sqrt
import kotlin.random.Random

data class SparseFlDelta(
    val itemIndex: Int,
    val deltaEmb: FloatArray,
    val deltaBias: Float,
)

data class GlobalFlItem(
    val movieId: Int,
    val itemIndex: Int,
    val embedding: FloatArray,
    val bias: Float,
)

/**
 * On-device BPR-MF.
 * Item factors are federated across devices (FedAvg). The local user vector stays strictly
 * on-device and is SGD-updated with proximal regularization toward the cold-start prior.
 */
class BprEngine(
    private var itemEmbeddings: Array<FloatArray>,
    private var itemBiases: FloatArray,
    var userEmbedding: FloatArray,
    private val lr: Float = 0.05f,
    private val weightDecay: Float = 1e-4f,
) {
    private val coldStartEmbedding: FloatArray = userEmbedding.copyOf()
    private var baseItemEmbeddings: Array<FloatArray> = Array(itemEmbeddings.size) { itemEmbeddings[it].copyOf() }
    private var baseItemBiases: FloatArray = itemBiases.copyOf()

    val dim: Int get() = userEmbedding.size
    val nItems: Int get() = itemEmbeddings.size
    var updateCount: Int = 0
        private set
    var lastLoss: Float = 0f
        private set
    var flRoundCount: Int = 0
        private set
    var flActive: Boolean = false
        private set

    fun score(itemIndex: Int): Float {
        val embs = itemEmbeddings
        val biases = itemBiases
        if (itemIndex !in embs.indices || itemIndex !in biases.indices) return Float.NEGATIVE_INFINITY
        var dot = 0f
        val q = embs[itemIndex]
        val p = userEmbedding
        for (d in p.indices) dot += p[d] * q[d]
        return dot + biases[itemIndex]
    }

    fun rankIndices(exclude: Set<Int> = emptySet()): List<Int> {
        return itemEmbeddings.indices
            .filter { it !in exclude }
            .sortedByDescending { score(it) }
    }

    /**
     * Cosine similarity over frozen item embeddings for "Similar Movies" rails.
     */
    fun similarIndices(itemIndex: Int, limit: Int = 8): List<Pair<Int, Float>> {
        if (itemIndex !in itemEmbeddings.indices || nItems < 2) return emptyList()
        val anchor = itemEmbeddings[itemIndex]
        var anchorNormSq = 0f
        for (d in anchor.indices) anchorNormSq += anchor[d] * anchor[d]
        val anchorNorm = sqrt(anchorNormSq)
        if (anchorNorm <= 1e-8f) return emptyList()

        val scored = ArrayList<Pair<Int, Float>>(nItems - 1)
        for (j in itemEmbeddings.indices) {
            if (j == itemIndex) continue
            val cand = itemEmbeddings[j]
            var dot = 0f
            var candNormSq = 0f
            for (d in anchor.indices) {
                dot += anchor[d] * cand[d]
                candNormSq += cand[d] * cand[d]
            }
            val denom = anchorNorm * sqrt(candNormSq)
            val cos = if (denom > 1e-8f) dot / denom else 0f
            scored.add(j to cos)
        }
        return scored.sortedByDescending { it.second }.take(limit)
    }

    fun resetToColdStart() {
        userEmbedding = coldStartEmbedding.copyOf()
        updateCount = 0
        lastLoss = 0f
    }

    fun step(positiveIndex: Int, negativeIndex: Int, stepLr: Float = lr) {
        if (positiveIndex !in itemEmbeddings.indices || negativeIndex !in itemEmbeddings.indices) return
        val qi = itemEmbeddings[positiveIndex]
        val qj = itemEmbeddings[negativeIndex]
        val xui = score(positiveIndex)
        val xuj = score(negativeIndex)
        val diff = (xui - xuj).coerceIn(-30f, 30f)
        val sigma = 1f / (1f + exp(-diff.toDouble()).toFloat())
        lastLoss = -ln((sigma + 1e-8).toDouble()).toFloat()
        val gradCoeff = sigma - 1f
        val p = userEmbedding
        val cold = coldStartEmbedding
        for (d in p.indices) {
            val g = gradCoeff * (qi[d] - qj[d]) + weightDecay * (p[d] - cold[d])
            p[d] -= stepLr * g
        }
        updateCount += 1
    }

    fun learnFromPositive(
        positiveIndex: Int,
        forbidden: Set<Int>,
        steps: Int = 4,
        rng: Random = Random.Default,
    ) {
        if (nItems < 2) return
        repeat(steps) {
            val neg = sampleNegative(positiveIndex, forbidden, rng) ?: return@repeat
            step(positiveIndex, neg)
        }
    }

    /**
     * Re-optimizes userEmbedding from cold-start over all active positive & explicit negative items.
     * Prevents forgetting earlier likes and cleanly unlearns removed favorites or low ratings.
     */
    fun retrainFromHistory(
        positives: List<Int>,
        explicitNegatives: List<Int> = emptyList(),
        epochs: Int = 6,
        negPerPos: Int = 4,
        seed: Int = 42,
    ) {
        userEmbedding = coldStartEmbedding.copyOf()
        updateCount = 0
        lastLoss = 0f
        if (positives.isEmpty() || nItems < 2) return

        val forbidden = positives.toSet()
        val rng = Random(seed)
        val effectiveLr = (lr * 0.7f).coerceAtLeast(0.01f)
        repeat(epochs) {
            for (pos in positives.shuffled(rng)) {
                for (neg in explicitNegatives) {
                    if (neg != pos && neg !in forbidden) {
                        step(pos, neg, effectiveLr)
                    }
                }
                repeat(negPerPos) {
                    val neg = sampleNegative(pos, forbidden, rng)
                    if (neg != null) {
                        step(pos, neg, effectiveLr)
                    }
                }
            }
        }
    }

    private fun sampleNegative(positiveIndex: Int, forbidden: Set<Int>, rng: Random): Int? {
        var neg = rng.nextInt(nItems)
        var guard = 0
        while ((neg == positiveIndex || neg in forbidden) && guard < 40) {
            neg = rng.nextInt(nItems)
            guard++
        }
        return if (neg != positiveIndex && neg !in forbidden) neg else null
    }

    /**
     * Stage 3.7: Warm-start a newly contributed movie's item embedding & bias
     * using genre-overlap averaging + norm calibration.
     */
    @Synchronized
    fun appendWarmStartItem(
        genresCsv: String,
        voteAverage: Double,
        existingGenresByIndex: Map<Int, String>,
    ): Int {
        val targetGenres = genresCsv.split("|", ",")
            .map { it.trim() }
            .filter { it.isNotEmpty() }
            .toSet()

        val newVec = FloatArray(dim)
        var biasAcc = 0.0
        var weightSum = 0.0

        for (idx in itemEmbeddings.indices) {
            val raw = existingGenresByIndex[idx] ?: continue
            val mGenres = raw.split("|", ",")
                .map { it.trim() }
                .filter { it.isNotEmpty() }
                .toSet()
            val overlap = targetGenres.intersect(mGenres).size
            if (overlap > 0) {
                val w = overlap.toDouble()
                val emb = itemEmbeddings[idx]
                for (d in 0 until dim) {
                    newVec[d] += (emb[d] * w).toFloat()
                }
                biasAcc += itemBiases[idx] * w
                weightSum += w
            }
        }

        if (weightSum > 0.0) {
            for (d in 0 until dim) {
                newVec[d] = (newVec[d] / weightSum).toFloat()
            }
            biasAcc /= weightSum
        } else if (itemEmbeddings.isNotEmpty()) {
            for (idx in itemEmbeddings.indices) {
                val emb = itemEmbeddings[idx]
                for (d in 0 until dim) {
                    newVec[d] += emb[d]
                }
                biasAcc += itemBiases[idx]
            }
            val inv = 1.0 / itemEmbeddings.size
            for (d in 0 until dim) newVec[d] = (newVec[d] * inv).toFloat()
            biasAcc *= inv
        }

        // Calibrate norm to dataset average
        var avgNorm = 0.0
        for (emb in itemEmbeddings) {
            var nSq = 0.0
            for (v in emb) nSq += v * v
            avgNorm += sqrt(nSq)
        }
        avgNorm = if (itemEmbeddings.isNotEmpty()) avgNorm / itemEmbeddings.size else 1.0
        var vecNormSq = 0.0
        for (v in newVec) vecNormSq += v * v
        val vecNorm = sqrt(vecNormSq)
        if (vecNorm > 1e-8 && avgNorm > 1e-8) {
            val scale = (avgNorm / vecNorm).toFloat()
            for (d in 0 until dim) newVec[d] *= scale
        }

        val ratingBoost = (((if (voteAverage > 0.0) voteAverage else 6.5) - 6.5) * 0.06)
            .coerceIn(-0.15, 0.25)
        val newBias = (biasAcc + ratingBoost).toFloat()

        val newIdx = itemEmbeddings.size
        baseItemEmbeddings = baseItemEmbeddings + arrayOf(newVec.copyOf())
        baseItemBiases = baseItemBiases + floatArrayOf(newBias)
        itemEmbeddings = itemEmbeddings + arrayOf(newVec)
        itemBiases = itemBiases + floatArrayOf(newBias)
        return newIdx
    }

    /**
     * On-device Federated Learning (sparse FedAvg):
     * Computes sparse item-factor deltas relative to the clean base item model using
     * only local userEmbedding + local interactions, without exposing userEmbedding.
     */
    @Synchronized
    fun runFederatedRoundAndExportDeltas(
        positives: List<Int>,
        explicitNegatives: List<Int>,
        localEpochs: Int = 3,
        fedAlpha: Float = 0.55f,
    ): Pair<Float, List<SparseFlDelta>> {
        flRoundCount += 1
        flActive = true
        if ((positives.isEmpty() && explicitNegatives.isEmpty()) || nItems < 2) {
            return 0f to emptyList()
        }

        val validPos = positives.filter { it in itemEmbeddings.indices }.distinct()
        val validNeg = explicitNegatives.filter { it in itemEmbeddings.indices && it !in validPos }.distinct()
        if (validPos.isEmpty() && validNeg.isEmpty()) {
            return 0f to emptyList()
        }

        val touched = (validPos + validNeg).toSet()
        val workEmb = HashMap<Int, FloatArray>(touched.size + 4)
        val workBias = HashMap<Int, Float>(touched.size + 4)
        fun baseVec(idx: Int): FloatArray =
            if (idx < baseItemEmbeddings.size) baseItemEmbeddings[idx] else itemEmbeddings[idx]
        fun baseBias(idx: Int): Float =
            if (idx < baseItemBiases.size) baseItemBiases[idx] else itemBiases[idx]

        for (idx in touched) {
            workEmb[idx] = baseVec(idx).copyOf()
            workBias[idx] = baseBias(idx)
        }

        val rng = Random(42 + flRoundCount)
        val stepLr = (lr * 0.5f).coerceAtLeast(0.015f)
        val forbidden = touched
        val refAnchors = mutableListOf<Int>()
        if (validPos.isEmpty() && validNeg.isNotEmpty()) {
            var attempts = 0
            while (refAnchors.size < 4 && attempts < 120) {
                val cand = rng.nextInt(nItems)
                if (cand !in forbidden && cand !in refAnchors) {
                    refAnchors.add(cand)
                    workEmb[cand] = baseVec(cand).copyOf()
                    workBias[cand] = baseBias(cand)
                }
                attempts++
            }
        }

        fun getVec(idx: Int): FloatArray = workEmb[idx] ?: baseVec(idx)
        fun getBias(idx: Int): Float = workBias[idx] ?: baseBias(idx)

        fun sgdPair(posIdx: Int, negIdx: Int, updatePos: Boolean, updateNeg: Boolean) {
            val qi = getVec(posIdx)
            val qj = getVec(negIdx)
            val bi = getBias(posIdx)
            val bj = getBias(negIdx)
            val p = userEmbedding
            var xui = bi
            var xuj = bj
            for (d in 0 until dim) {
                xui += p[d] * qi[d]
                xuj += p[d] * qj[d]
            }
            val diff = (xui - xuj).coerceIn(-30f, 30f)
            val sigma = 1f / (1f + exp(-diff.toDouble()).toFloat())
            lastLoss = -ln((sigma + 1e-8).toDouble()).toFloat()
            val gradCoeff = sigma - 1f

            if (updatePos) {
                val targetVec = workEmb[posIdx]
                if (targetVec != null) {
                    for (d in 0 until dim) {
                        targetVec[d] = qi[d] - stepLr * (gradCoeff * p[d] + weightDecay * qi[d])
                    }
                    workBias[posIdx] = bi - stepLr * (gradCoeff + weightDecay * bi)
                }
            }
            if (updateNeg) {
                val targetVec = workEmb[negIdx]
                if (targetVec != null) {
                    for (d in 0 until dim) {
                        targetVec[d] = qj[d] - stepLr * (-gradCoeff * p[d] + weightDecay * qj[d])
                    }
                    workBias[negIdx] = bj - stepLr * (-gradCoeff + weightDecay * bj)
                }
            }
            updateCount += 1
        }

        repeat(localEpochs) {
            if (validPos.isNotEmpty()) {
                for (pos in validPos.shuffled(rng)) {
                    for (neg in validNeg) {
                        if (neg != pos) sgdPair(pos, neg, updatePos = true, updateNeg = true)
                    }
                    repeat(4) {
                        val neg = sampleNegative(pos, forbidden, rng)
                        if (neg != null) {
                            sgdPair(pos, neg, updatePos = true, updateNeg = false)
                        }
                    }
                }
            } else {
                for (neg in validNeg) {
                    for (ref in refAnchors) {
                        sgdPair(ref, neg, updatePos = false, updateNeg = true)
                    }
                }
            }
        }

        var totalDelta = 0.0
        val outDeltas = ArrayList<SparseFlDelta>(touched.size)
        for (idx in touched.sorted()) {
            val bVec = baseVec(idx)
            val bBias = baseBias(idx)
            val wVec = workEmb[idx] ?: continue
            val wBias = workBias[idx] ?: continue
            val dVec = FloatArray(dim)
            for (d in 0 until dim) {
                val dv = fedAlpha * (wVec[d] - bVec[d])
                dVec[d] = dv
                totalDelta += kotlin.math.abs(dv)
            }
            val dBias = fedAlpha * (wBias - bBias)
            totalDelta += kotlin.math.abs(dBias)
            outDeltas.add(SparseFlDelta(itemIndex = idx, deltaEmb = dVec, deltaBias = dBias))
        }
        return totalDelta.toFloat() to outDeltas
    }

    fun runFederatedRound(
        positives: List<Int>,
        explicitNegatives: List<Int>,
        localEpochs: Int = 2,
        fedAlpha: Float = 0.35f,
    ): Float = runFederatedRoundAndExportDeltas(positives, explicitNegatives, localEpochs, fedAlpha).first

    @Synchronized
    fun applyGlobalItemUpdates(
        movieIdToItemIndex: Map<Int, Int>,
        updates: List<GlobalFlItem>,
    ): Int {
        var applied = 0
        for (u in updates) {
            val idx = movieIdToItemIndex[u.movieId] ?: u.itemIndex
            if (idx !in itemEmbeddings.indices || idx !in itemBiases.indices) continue
            if (u.embedding.size != dim) continue
            itemEmbeddings[idx] = u.embedding.copyOf()
            itemBiases[idx] = u.bias
            applied++
        }
        return applied
    }

    fun embeddingCsv(): String = userEmbedding.joinToString(",") { it.toString() }

    companion object {
        fun parseCsv(csv: String): FloatArray =
            csv.split(",").map { it.toFloat() }.toFloatArray()
    }
}
