#ifndef CALLIOPE_CONFIG_H
#define CALLIOPE_CONFIG_H
/* Override with -D in the build, or change these guarded project defaults.
   Every Calliope translation unit and the bank converter must use one mode. */
#ifndef CALLIOPE_HYBRID
#define CALLIOPE_HYBRID 0
#endif
#ifndef CALLIOPE_HOST_PCM
#define CALLIOPE_HOST_PCM 0
#endif
#if (CALLIOPE_HYBRID != 0 && CALLIOPE_HYBRID != 1)
#error CALLIOPE_HYBRID must be 0 or 1
#endif
#if (CALLIOPE_HOST_PCM != 0 && CALLIOPE_HOST_PCM != 1)
#error CALLIOPE_HOST_PCM must be 0 or 1
#endif
#if CALLIOPE_HOST_PCM && !CALLIOPE_HYBRID
#error CALLIOPE_HOST_PCM requires CALLIOPE_HYBRID
#endif
#ifndef CALLIOPE_PCM_VOICES
#define CALLIOPE_PCM_VOICES 1
#endif
#if CALLIOPE_PCM_VOICES != 1 && CALLIOPE_PCM_VOICES != 2
#error CALLIOPE_PCM_VOICES must be 1 or 2
#endif
#if CALLIOPE_PCM_VOICES == 2 && CALLIOPE_HYBRID
#error Two PCM voices require the pure Z80 driver
#endif
#ifndef CALLIOPE_FAST_PCM
#define CALLIOPE_FAST_PCM 0
#endif
#if CALLIOPE_FAST_PCM && (CALLIOPE_FAST_PCM != 1 || CALLIOPE_PCM_VOICES != 2 || CALLIOPE_HYBRID)
#error CALLIOPE_FAST_PCM requires two pure Z80 PCM voices
#endif
#if CALLIOPE_HYBRID
#define CALLIOPE_PCM_TIMER_A 1020
#elif CALLIOPE_FAST_PCM
#define CALLIOPE_PCM_TIMER_A 1018
#else
#define CALLIOPE_PCM_TIMER_A 1016
#endif
#endif
