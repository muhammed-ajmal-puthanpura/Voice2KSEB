import React from 'react';

export function WaveformBars({
  levels,
  active = false,
  color = '#f6a821',
  idleColor = 'rgba(180, 222, 222, 0.28)',
  bars = 44,
  height = 54,
}: {
  levels?: number[];
  active?: boolean;
  color?: string;
  idleColor?: string;
  bars?: number;
  height?: number;
}) {
  const data = Array.from({ length: bars }, (_, i) => {
    if (levels && levels.length) return levels[i % levels.length] || 0.06;
    return active ? 0.45 : 0.12;
  });
  const bw = 3;
  const gap = Math.max(2, Math.round((720 / bars) * 0.42));
  const totalW = bars * (bw + gap);
  return (
    <svg className="waveform-svg" viewBox={`0 0 ${totalW} ${height}`} role="img" aria-label={active ? 'Live microphone audio levels' : 'Audio levels idle'}>
      {data.map((v, i) => {
        const h = Math.max(3, Math.min(height, v * height));
        const y = (height - h) / 2;
        return (
          <rect
            key={i}
            x={i * (bw + gap)}
            y={y}
            width={bw}
            height={h}
            rx={1.5}
            fill={active || v > 0.16 ? color : idleColor}
            opacity={active ? 0.55 + v * 0.45 : 0.85}
            style={{ transition: 'height 70ms linear, y 70ms linear' }}
          />
        );
      })}
    </svg>
  );
}
