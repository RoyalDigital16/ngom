<script setup lang="ts">
import type { DubbingJob } from '~/types/dubbing'

const route = useRoute()
const config = useRuntimeConfig()
const jobId = computed(() => String(route.params.id))

const job = ref<DubbingJob | null>(null)
const isSaving = ref(false)
const isRendering = ref(false)
const errorMsg = ref<string | null>(null)
let pollTimer: ReturnType<typeof setInterval> | null = null

async function fetchJob() {
  try {
    const data = await $fetch<DubbingJob>(`${config.public.apiBase}/api/jobs/${jobId.value}`)
    job.value = data

    const terminal = data.status === 'completed' || data.status === 'failed' || data.status === 'ready_for_review'
    if (terminal && pollTimer) {
      clearInterval(pollTimer)
      pollTimer = null
    }
  } catch (err: unknown) {
    errorMsg.value = err instanceof Error ? err.message : 'Impossible de charger la tâche.'
  }
}

async function saveEdits() {
  if (!job.value) return
  isSaving.value = true
  errorMsg.value = null
  try {
    const updated = await $fetch<DubbingJob>(
      `${config.public.apiBase}/api/jobs/${jobId.value}/segments`,
      {
        method: 'PATCH',
        body: {
          speakers: job.value.speakers,
          segments: job.value.segments,
        },
      },
    )
    job.value = updated
  } catch (err: unknown) {
    errorMsg.value = err instanceof Error ? err.message : 'Erreur lors de la sauvegarde.'
  } finally {
    isSaving.value = false
  }
}

async function startRender() {
  if (!job.value) return
  await saveEdits()
  isRendering.value = true
  errorMsg.value = null
  try {
    await $fetch(`${config.public.apiBase}/api/jobs/${jobId.value}/render`, {
      method: 'POST',
    })
    await fetchJob()
    if (!pollTimer) {
      pollTimer = setInterval(fetchJob, 3000)
    }
  } catch (err: unknown) {
    errorMsg.value = err instanceof Error ? err.message : 'Erreur au lancement du rendu.'
  } finally {
    isRendering.value = false
  }
}

function mediaUrl(relOrApiPath: string | null) {
  if (!relOrApiPath) return ''
  if (relOrApiPath.startsWith('http')) return relOrApiPath
  if (relOrApiPath.startsWith('/api/')) return `${config.public.apiBase}${relOrApiPath}`
  return `${config.public.apiBase}/api/jobs/${jobId.value}/media/${relOrApiPath}`
}

function formatTime(sec: number) {
  const m = Math.floor(sec / 60)
  const s = (sec % 60).toFixed(1).padStart(4, '0')
  return `${m}:${s}`
}

onMounted(async () => {
  await fetchJob()
  if (job.value && !['completed', 'failed', 'ready_for_review'].includes(job.value.status)) {
    pollTimer = setInterval(fetchJob, 3000)
  }
})

onUnmounted(() => {
  if (pollTimer) clearInterval(pollTimer)
})
</script>

<template>
  <div class="space-y-6">
    <div class="flex flex-wrap items-center justify-between gap-4">
      <div>
        <NuxtLink to="/" class="text-xs text-primary-400 hover:underline">
          ← Nouvelle traduction
        </NuxtLink>
        <h1 class="mt-1 text-2xl font-bold text-white">Studio de doublage</h1>
      </div>

      <UBadge v-if="job" color="primary" variant="subtle" size="lg">
        {{ job.status }} ({{ job.progress }}%)
      </UBadge>
    </div>

    <UAlert
      v-if="errorMsg || job?.error"
      color="error"
      variant="soft"
      icon="i-lucide-alert-circle"
      :title="errorMsg || job?.error || 'Erreur'"
      role="alert"
    />

    <!-- Progress Card -->
    <UCard v-if="job" class="bg-gray-900 border-gray-800">
      <div class="space-y-2">
        <div class="flex items-center justify-between text-sm">
          <span class="font-medium text-gray-200">{{ job.current_step }}</span>
          <span class="text-gray-400">{{ job.progress }}%</span>
        </div>
        <UProgress v-model="job.progress" />
      </div>
    </UCard>

    <!-- Completed Video Preview -->
    <UCard v-if="job?.status === 'completed' && job.dubbed_video_url" class="bg-gray-900 border-gray-800">
      <template #header>
        <div class="flex flex-wrap items-center justify-between gap-3">
          <h2 class="text-lg font-semibold text-white">Résultat final</h2>
          <div class="flex flex-wrap items-center gap-2">
            <UButton
              :href="mediaUrl(job.dubbed_video_url)"
              download="dubbed.mp4"
              icon="i-lucide-download"
              color="primary"
              size="sm"
            >
              Télécharger MP4
            </UButton>
            <UButton
              v-if="job.subtitle_srt_url"
              :href="mediaUrl(job.subtitle_srt_url)"
              download="dubbed.srt"
              icon="i-lucide-captions"
              variant="outline"
              size="sm"
            >
              Sous-titres .SRT
            </UButton>
          </div>
        </div>
      </template>

      <div class="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div class="space-y-1.5">
          <p class="text-xs font-medium text-primary-400">Version doublée ({{ job.target_lang }})</p>
          <video
            controls
            class="w-full rounded-lg border border-gray-800 bg-black max-h-[420px]"
            :src="mediaUrl(job.dubbed_video_url)"
          />
        </div>
        <div v-if="job.original_video_url" class="space-y-1.5">
          <p class="text-xs font-medium text-gray-400">Version originale ({{ job.source_lang }})</p>
          <video
            controls
            class="w-full rounded-lg border border-gray-800 bg-black max-h-[420px]"
            :src="mediaUrl(job.original_video_url)"
          />
        </div>
      </div>
    </UCard>

    <!-- Speakers Panel -->
    <UCard v-if="job && job.speakers.length > 0" class="bg-gray-900 border-gray-800">
      <template #header>
        <h2 class="text-lg font-semibold text-white">
          Voix détectées ({{ job.speakers.length }}) — Échantillons NeuTTS
        </h2>
      </template>

      <div class="grid grid-cols-1 gap-4 md:grid-cols-2">
        <div
          v-for="spk in job.speakers"
          :key="spk.id"
          class="rounded-lg border border-gray-800 bg-gray-950/60 p-4 space-y-3"
        >
          <div class="flex items-center justify-between gap-2">
            <UInput v-model="spk.label" size="sm" class="font-medium" />
            <span class="text-xs text-gray-400">{{ spk.total_duration_sec }}s de parole</span>
          </div>
          <audio
            v-if="spk.reference_audio_url"
            controls
            class="w-full h-9"
            :src="mediaUrl(spk.reference_audio_url)"
          />
          <p v-if="spk.reference_text" class="text-xs text-gray-400 italic">
            « {{ spk.reference_text }} »
          </p>
        </div>
      </div>
    </UCard>

    <!-- Segments Editor -->
    <UCard v-if="job && job.segments.length > 0" class="bg-gray-900 border-gray-800">
      <template #header>
        <div class="flex flex-wrap items-center justify-between gap-3">
          <h2 class="text-lg font-semibold text-white">
            Timeline &amp; Traductions ({{ job.segments.length }} segments)
          </h2>
          <div class="flex gap-2">
            <UButton
              type="button"
              variant="outline"
              color="neutral"
              icon="i-lucide-save"
              :loading="isSaving"
              @click="saveEdits"
            >
              Sauvegarder
            </UButton>
            <UButton
              type="button"
              color="primary"
              icon="i-lucide-play"
              :loading="isRendering"
              @click="startRender"
            >
              Générer le doublage (NeuTTS)
            </UButton>
          </div>
        </div>
      </template>

      <div class="space-y-3">
        <div
          v-for="seg in job.segments"
          :key="seg.id"
          class="rounded-lg border border-gray-800 bg-gray-950/60 p-3 space-y-2"
        >
          <div class="flex flex-wrap items-center justify-between gap-2 text-xs text-gray-400">
            <span class="font-mono text-primary-400">
              {{ formatTime(seg.start) }} → {{ formatTime(seg.end) }}
            </span>
            <div class="flex items-center gap-2">
              <UBadge v-if="seg.speed_ratio && seg.speed_ratio > 1" color="warning" variant="soft" size="xs">
                Vitesse {{ seg.speed_ratio }}x
              </UBadge>
              <USelect
                v-model="seg.speaker_id"
                :items="job.speakers.map((s) => ({ label: s.label, value: s.id }))"
                size="xs"
                class="w-36"
              />
            </div>
          </div>

          <p class="text-xs text-gray-400">{{ seg.original_text }}</p>
          <UTextarea
            v-model="seg.translated_text"
            :rows="2"
            class="w-full text-sm"
            placeholder="Texte traduit..."
          />
        </div>
      </div>
    </UCard>
  </div>
</template>
