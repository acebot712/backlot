import React from 'react';
import {AbsoluteFill, OffthreadVideo, Series, interpolate, staticFile, useCurrentFrame, useVideoConfig} from 'remotion';

export type Style = {ink: string; ground: string; accent: string; display: string; text: string};
export type Card = {type: 'card'; seconds: number; title: string; subtitle?: string};
export type Clip = {
  type: 'clip';
  src: string; // a file in the artifact folder (the public folder)
  seconds: number;
  fadeIn?: number; // seconds of fade from the ground colour
  label?: string;
  caption?: string;
  lowerThird?: {name: string; role?: string};
};
export type Scene = Card | Clip;
export type TimelineProps = {fps?: number; width?: number; height?: number; style?: Partial<Style>; scenes: Scene[]};

const DEFAULTS: Style = {
  ink: '#e9eef0',
  ground: '#10202a',
  accent: '#e0b12a',
  display: 'Impact, Haettenschweiler, sans-serif',
  text: 'Helvetica Neue, Arial, sans-serif',
};

export const sceneFrames = (s: Scene, fps: number) => Math.max(1, Math.round(s.seconds * fps));

// 0 to 1 over the first `seconds` of the current scene, then held.
const useRise = (seconds: number, delay = 0) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  return interpolate(frame, [delay * fps, (delay + seconds) * fps], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
};

const CardScene: React.FC<{scene: Card; style: Style}> = ({scene, style}) => {
  const {height} = useVideoConfig();
  const title = useRise(0.4);
  const sub = useRise(0.4, 0.3);
  return (
    <AbsoluteFill style={{background: style.ground, color: style.ink, justifyContent: 'center', alignItems: 'center', textAlign: 'center'}}>
      <div style={{fontFamily: style.display, fontSize: height * 0.17, lineHeight: 1, letterSpacing: 2, opacity: title, transform: `translateY(${(1 - title) * 24}px)`}}>
        {scene.title}
      </div>
      <div style={{width: `${title * 30}%`, height: 4, background: style.accent, margin: `${height * 0.035}px 0`}} />
      {scene.subtitle ? <div style={{fontFamily: style.text, fontSize: height * 0.06, color: style.accent, opacity: sub}}>{scene.subtitle}</div> : null}
    </AbsoluteFill>
  );
};

const ClipScene: React.FC<{scene: Clip; style: Style}> = ({scene, style}) => {
  const {height} = useVideoConfig();
  const fade = useRise(scene.fadeIn || 0.001);
  const tag = useRise(0.3, 0.2);
  const cap = useRise(0.3, 0.5);
  const u = height / 100; // one percent of the height: sizes scale with the frame
  return (
    <AbsoluteFill style={{background: style.ground}}>
      <AbsoluteFill style={{opacity: fade}}>
        <OffthreadVideo src={staticFile(scene.src)} style={{width: '100%', height: '100%', objectFit: 'cover'}} />
      </AbsoluteFill>
      {scene.label ? (
        <div style={{position: 'absolute', top: 5 * u, left: 0, background: style.accent, color: style.ground, fontFamily: style.display,
          fontSize: 5.5 * u, padding: `${1.2 * u}px ${4 * u}px ${1.2 * u}px ${5 * u}px`, clipPath: 'polygon(0 0, 100% 0, calc(100% - 14px) 100%, 0 100%)',
          transform: `translateX(${(tag - 1) * 100}%)`}}>
          {scene.label}
        </div>
      ) : null}
      {scene.lowerThird ? (
        <div style={{position: 'absolute', left: 5 * u, bottom: (scene.caption ? 20 : 8) * u, borderLeft: `${0.8 * u}px solid ${style.accent}`,
          paddingLeft: 2 * u, color: style.ink, opacity: tag, textShadow: '0 2px 8px rgba(0,0,0,0.7)'}}>
          <div style={{fontFamily: style.display, fontSize: 7 * u, lineHeight: 1}}>{scene.lowerThird.name}</div>
          {scene.lowerThird.role ? <div style={{fontFamily: style.text, fontSize: 4 * u, color: style.accent}}>{scene.lowerThird.role}</div> : null}
        </div>
      ) : null}
      {scene.caption ? (
        <div style={{position: 'absolute', left: 0, right: 0, bottom: 0, padding: `${6 * u}px ${5 * u}px ${4 * u}px`, color: style.ink,
          fontFamily: style.text, fontSize: 4.6 * u, background: 'linear-gradient(transparent, rgba(0,0,0,0.75))', opacity: cap}}>
          {scene.caption}
        </div>
      ) : null}
    </AbsoluteFill>
  );
};

export const Timeline: React.FC<TimelineProps> = ({scenes, style}) => {
  const {fps} = useVideoConfig();
  const st = {...DEFAULTS, ...style};
  return (
    <Series>
      {scenes.map((s, i) => (
        <Series.Sequence key={i} durationInFrames={sceneFrames(s, fps)}>
          {s.type === 'card' ? <CardScene scene={s} style={st} /> : <ClipScene scene={s} style={st} />}
        </Series.Sequence>
      ))}
    </Series>
  );
};
