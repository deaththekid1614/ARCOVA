interface AlbyMentorProps {
  message: string;
  stage?: string;
  compact?: boolean;
}

export default function AlbyMentor({
  message,
  stage = "ALBY Awakening",
  compact = false,
}: AlbyMentorProps) {
  return (
    <div className="alby-box">
      <div className="alby-avatar" aria-hidden="true">
        🦉
      </div>
      <div>
        <div className="alby-caption">
          ALBY 2D RETRO · {stage}
        </div>
        {!compact && (
          <div style={{ marginTop: 4, fontSize: 14, color: "var(--text)" }}>
            {message}
          </div>
        )}
      </div>
    </div>
  );
}