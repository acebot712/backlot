import React from 'react';
import {CalculateMetadataFunction, Composition} from 'remotion';
import {Timeline, TimelineProps, sceneFrames} from './Timeline';

// The composition's size, frame rate and length all come from timeline.json (passed with --props).
const calculateMetadata: CalculateMetadataFunction<TimelineProps> = ({props}) => {
  const fps = props.fps ?? 24;
  return {
    fps,
    width: props.width ?? 864,
    height: props.height ?? 480,
    durationInFrames: Math.max(1, props.scenes.reduce((sum, s) => sum + sceneFrames(s, fps), 0)),
  };
};

export const Root: React.FC = () => (
  <Composition
    id="Timeline"
    component={Timeline}
    width={864}
    height={480}
    fps={24}
    durationInFrames={48}
    defaultProps={{scenes: [{type: 'card', seconds: 2, title: 'TIMELINE', subtitle: 'Pass --props=timeline.json'}]} as TimelineProps}
    calculateMetadata={calculateMetadata}
  />
);
