import { useEffect, useRef, useState } from "react";
import { LessonDetail, ScenePublic } from "../api";
import AlbyMentor from "./AlbyMentor";

interface LessonPlayerProps {
  lesson: LessonDetail;
  onCompleteLesson: () => void;
  completing: boolean;
}

const PLAYBACK_SPEEDS = [0.75, 1, 1.25, 1.5];

export default function LessonPlayer({
  lesson,
  onCompleteLesson,
  completing,
}: LessonPlayerProps) {
  const scenes: ScenePublic[] = lesson.scenes ?? [];
  const [sceneIndex, setSceneIndex] = useState(0);
  const [speed, setSpeed] = useState(1);
  const [showCaptions, setShowCaptions] = useState(true);
  const [isPlaying, setIsPlaying] = useState(false);
  const [audioError, setAudioError] = useState<string | null>(null);

  const audioRef = useRef<HTMLAudioElement | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);

  const activeScene = scenes.length > 0 ? scenes[sceneIndex] : null;
  const activeAudioUrl = activeScene?.audio_url ?? lesson.audio_url;
  const activeVideoUrl = activeScene?.video_url ?? lesson.video_url;
  const captionText =
    activeScene?.narration_text ??
    lesson.summary ??
    "Narration for this lesson will play here.";

  // Reset when lesson changes
  useEffect(() => {
    setSceneIndex(0);
    setIsPlaying(false);
    setAudioError(null);
  }, [lesson.id]);

  // Keep playbackRate in sync
  useEffect(() => {
    if (audioRef.current) {
      audioRef.current.playbackRate = speed;
    }
    if (videoRef.current) {
      videoRef.current.playbackRate = speed;
    }
  }, [speed, sceneIndex]);

  // Sync muted video with audio play/pause/seek
  useEffect(() => {
    const audio = audioRef.current;
    const video = videoRef.current;
    if (!audio || !video) return;

    const handlePlay = () => {
      setIsPlaying(true);
      video.currentTime = audio.currentTime;
      video.play().catch(() => {
        // ignore autoplay/video play errors; audio is primary
      });
    };
    const handlePause = () => {
      setIsPlaying(false);
      video.pause();
    };
    const handleTimeUpdate = () => {
      if (Math.abs(video.currentTime - audio.currentTime) > 0.3) {
        try {
          video.currentTime = audio.currentTime;
        } catch {
          // ignore seek errors before metadata loads
        }
      }
    };
    const handleEnded = () => {
      setIsPlaying(false);
      video.pause();
    };

    audio.addEventListener("play", handlePlay);
    audio.addEventListener("pause", handlePause);
    audio.addEventListener("timeupdate", handleTimeUpdate);
    audio.addEventListener("ended", handleEnded);
    return () => {
      audio.removeEventListener("play", handlePlay);
      audio.removeEventListener("pause", handlePause);
      audio.removeEventListener("timeupdate", handleTimeUpdate);
      audio.removeEventListener("ended", handleEnded);
    };
  }, [sceneIndex, activeAudioUrl, activeVideoUrl]);

  function selectScene(nextIndex: number) {
    if (nextIndex < 0 || nextIndex >= scenes.length) return;
    setSceneIndex(nextIndex);
    setIsPlaying(false);
    setAudioError(null);
  }

  function handleAudioEnded() {
    if (sceneIndex + 1 < scenes.length) {
      const next = sceneIndex + 1;
      setSceneIndex(next);
      // auto-play next scene after state update
      setTimeout(() => {
        const audio = audioRef.current;
        if (audio) {
          audio.playbackRate = speed;
          audio.play().catch(() => {
            // browser may block autoplay until user gesture
          });
        }
      }, 50);
    }
  }

  function handleReplay() {
    const audio = audioRef.current;
    if (!audio) return;
    audio.currentTime = 0;
    if (videoRef.current) videoRef.current.currentTime = 0;
    audio.playbackRate = speed;
    audio.play().catch(() => setAudioError("Unable to start audio playback."));
  }

  function togglePlayPause() {
    const audio = audioRef.current;
    if (!audio) return;
    if (audio.paused) {
      audio.playbackRate = speed;
      audio.play().catch(() => setAudioError("Unable to start audio playback."));
    } else {
      audio.pause();
    }
  }

  return (
    <div className="card">
      <div style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
        <div>
          <h2 className="section-title" style={{ marginBottom: 4 }}>
            {lesson.sequence_index}. {lesson.title}
          </h2>
          <div className="muted" style={{ fontSize: 14 }}>
            {lesson.summary}
          </div>
        </div>
        <div className="xp-pill" title="XP reward for completing this lesson">
          ⚡ +{lesson.xp_reward} XP
        </div>
      </div>

      {lesson.learning_objective && (
        <div className="info-box" style={{ marginTop: 14, marginBottom: 14 }}>
          <strong>Learning objective:</strong> {lesson.learning_objective}
        </div>
      )}

      <div className="player-placeholder" style={{ marginTop: 14 }}>
        {/* Visual stage: muted video if present, else 2D retro ALBY */}
        <div className="player-stage">
          {activeVideoUrl ? (
            <video
              ref={videoRef}
              src={activeVideoUrl}
              muted
              playsInline
              preload="metadata"
              className="player-stage-video"
            >
              {(activeScene?.subtitle_url ?? lesson.subtitle_url) && (
                <track
                  kind="subtitles"
                  src={activeScene?.subtitle_url ?? lesson.subtitle_url ?? undefined}
                  label="Lesson captions"
                  default={showCaptions}
                />
              )}
            </video>
          ) : (
            <>
              <div className="player-owl" aria-hidden="true">
                🦉
              </div>
              <div className="scene-narration">
                {activeScene?.narration_text ?? "2D retro ALBY placeholder scene"}
              </div>
              <div className="scene-narration-sub">
                {lesson.video_asset_key
                  ? "Visual placeholder (video engine will plug in later)"
                  : "ALBY 2D retro mode"}
              </div>
            </>
          )}
        </div>

        {/* Scene chips */}
        {scenes.length > 1 && (
          <div className="scene-strip" role="tablist" aria-label="Lesson scenes">
            {scenes.map((s, idx) => (
              <button
                key={s.id}
                type="button"
                role="tab"
                aria-selected={idx === sceneIndex}
                className={`scene-chip ${idx === sceneIndex ? "scene-chip-active" : ""}`}
                onClick={() => selectScene(idx)}
              >
                Scene {s.sequence_index}
              </button>
            ))}
          </div>
        )}

        {/* Audio element (primary) */}
        {activeAudioUrl ? (
          <audio
            ref={audioRef}
            src={activeAudioUrl}
            preload="metadata"
            onEnded={handleAudioEnded}
            onError={() => setAudioError("Failed to load audio for this scene.")}
            style={{ display: "none" }}
          />
        ) : (
          <div className="error-box" style={{ marginBottom: 10 }}>
            No audio asset is available for this lesson yet.
          </div>
        )}

        {audioError && (
          <div className="error-box" style={{ marginBottom: 10 }}>
            {audioError}
          </div>
        )}

        <div className="audio-row">
          <button
            type="button"
            className="btn btn-primary btn-small"
            onClick={togglePlayPause}
            disabled={!activeAudioUrl}
          >
            {isPlaying ? "⏸ Pause" : "▶ Play"}
          </button>

          <button
            type="button"
            className="btn btn-small"
            onClick={handleReplay}
            disabled={!activeAudioUrl}
          >
            ↺ Replay
          </button>

          <label className="muted" style={{ fontSize: 13, display: "flex", alignItems: "center", gap: 6 }}>
            Speed
            <select
              className="speed-select"
              value={speed}
              onChange={(e) => setSpeed(Number(e.target.value))}
              aria-label="Playback speed"
            >
              {PLAYBACK_SPEEDS.map((sp) => (
                <option key={sp} value={sp}>
                  {sp}x
                </option>
              ))}
            </select>
          </label>

          <button
            type="button"
            className="btn btn-secondary btn-small"
            onClick={() => setShowCaptions((prev) => !prev)}
            aria-pressed={showCaptions}
          >
            {showCaptions ? "CC On" : "CC Off"}
          </button>
        </div>

        {showCaptions && (
          <div
            aria-live="polite"
            style={{
              marginTop: 12,
              padding: "10px 12px",
              background: "#0c0f16",
              border: "1px solid var(--border)",
              borderRadius: 8,
              fontSize: 14,
              color: "var(--text)",
            }}
          >
            <div className="alby-caption" style={{ marginBottom: 4 }}>
              Subtitle / Narration
            </div>
            {captionText}
          </div>
        )}
      </div>

      <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
        <button
          type="button"
          className="btn btn-primary"
          disabled={completing || lesson.is_completed}
          onClick={onCompleteLesson}
        >
          {lesson.is_completed
            ? "Lesson completed ✓"
            : completing
            ? "Saving..."
            : "Mark lesson complete"}
        </button>
        {lesson.is_completed && (
          <span className="pill pill-ok">Progress saved on server</span>
        )}
      </div>

      {(lesson.worked_example || lesson.recap_text) && (
        <div className="lesson-support-grid">
          {lesson.worked_example && (
            <div className="support-box">
              <h4>Worked Example</h4>
              <div>{lesson.worked_example}</div>
            </div>
          )}
          {lesson.recap_text && (
            <div className="support-box">
              <h4>Recap</h4>
              <div>{lesson.recap_text}</div>
            </div>
          )}
        </div>
      )}

      <div style={{ marginTop: 16 }}>
        <AlbyMentor
          compact
          stage="ALBY 2D Retro"
          message="Audio is the primary track in this player; visuals and video engine will sync through the shared scene contract."
        />
      </div>
    </div>
  );
}
