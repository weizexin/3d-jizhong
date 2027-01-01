import { useEffect, useRef, useState } from 'react';
import { CAMPUS_ASSET_REVISION, resolveAssetUrl } from '../engine/assetUrl';

const MUSIC_TRACKS = [
  { id: 'han-tian-lei', label: '旱天雷（中国唱片）', file: 'han-tian-lei.mp3' },
  { id: 'our-sun-yat-sen', label: '我们的孙中山', file: 'our-sun-yat-sen.mp3' },
  { id: 'new-morning', label: 'New Morning（Bandari）', file: 'new-morning.flac' },
] as const;

type Track = (typeof MUSIC_TRACKS)[number];
type Playback = 'paused' | 'loading' | 'playing' | 'error';

export function useBackgroundMusic(settingsOpen: boolean) {
  const [tracks, setTracks] = useState<Track[] | null>(null);
  const [selection, setSelection] = useState<Track | undefined>();
  const [playback, setPlayback] = useState<Playback>('paused');
  const [volume, setVolume] = useState(0.4);
  const player = useRef<HTMLAudioElement | null>(null);
  const playerTrack = useRef<Track | null>(null);
  const requestNumber = useRef(0);
  const selected = selection ?? tracks?.[0];
  const active = playback === 'playing' || playback === 'loading';

  useEffect(() => {
    if (!settingsOpen || tracks !== null) return;
    const controller = new AbortController();
    const url = resolveAssetUrl(`assets/bgm/catalog.json?rev=${CAMPUS_ASSET_REVISION}`);
    fetch(url, { signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) return [];
        const data: unknown = await response.json();
        return Array.isArray(data) ? MUSIC_TRACKS.filter(({ id }) => data.includes(id)) : [];
      })
      .then((available) => {
        if (!controller.signal.aborted) setTracks(available);
      })
      .catch(() => {
        if (!controller.signal.aborted) setTracks([]);
      });
    return () => controller.abort();
  }, [settingsOpen, tracks]);

  useEffect(() => () => {
    requestNumber.current += 1;
    if (player.current) {
      player.current.onerror = null;
      player.current.pause();
      player.current.removeAttribute('src');
      player.current.load();
      player.current = null;
      playerTrack.current = null;
    }
  }, []);

  function play(track: Track) {
    const audio = player.current ?? new Audio();
    player.current = audio;
    const request = ++requestNumber.current;
    audio.onerror = () => {
      if (request === requestNumber.current) setPlayback('error');
    };
    audio.loop = true;
    audio.volume = volume;
    audio.preload = 'none';
    if (playerTrack.current !== track || audio.error) {
      audio.src = resolveAssetUrl(`assets/bgm/${track.file}?rev=${CAMPUS_ASSET_REVISION}`);
      playerTrack.current = track;
    }
    setPlayback('loading');
    void audio.play().then(
      () => {
        if (request === requestNumber.current) setPlayback('playing');
      },
      () => {
        if (request === requestNumber.current) setPlayback('error');
      },
    );
  }

  function toggle() {
    if (active) {
      requestNumber.current += 1;
      player.current?.pause();
      setPlayback('paused');
    } else if (selected) {
      play(selected);
    }
  }

  function choose(id: string) {
    const track = tracks?.find((entry) => entry.id === id);
    if (!track || track === selected) return;
    setSelection(track);
    if (active) play(track);
    else setPlayback('paused');
  }

  function changeVolume(value: number) {
    setVolume(value);
    if (player.current) player.current.volume = value;
  }

  return { tracks, selected, active, playback, volume, toggle, choose, changeVolume };
}
