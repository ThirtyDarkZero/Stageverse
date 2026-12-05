// StageVerse live shows that TDZ Distribution can open.
// Goes in the TDZ Distro app at src/config/stageverseShows.ts.
//
// streamUrl: the embed address the streaming host gives us
// (Eagle 3D Streaming: Dashboard > your app > "Share / Embed" link).
// Leave it empty until the show is uploaded; the page then says "not streaming yet".

export type StageVerseShow = {
  slug: string;            // the address: /live/<slug>
  artist: string;
  title: string;
  artistId?: string;       // TDZ artist id, to link the artist page back to this show
  startsAt?: string;       // ISO time, e.g. "2027-01-15T02:00:00Z"
  maxMinutes?: number;     // hard stop per fan, keeps the bill bounded
  streamUrl: string;
};

export const STAGEVERSE_SHOWS: StageVerseShow[] = [
  {
    slug: "arizona-rae",
    artist: "Arizona Rae",
    title: "Live at the Obsidian Stadium",
    maxMinutes: 90,
    streamUrl: "",
  },
];

export const findShow = (slug?: string) => STAGEVERSE_SHOWS.find((s) => s.slug === slug);
export const showForArtist = (artistId?: string) =>
  artistId ? STAGEVERSE_SHOWS.find((s) => s.artistId === artistId) : undefined;
