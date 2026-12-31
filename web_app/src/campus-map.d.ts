declare module 'virtual:campus-map' {
  type Landmark = import('./types').Landmark;
  type Vec3Tuple = import('./types').Vec3Tuple;

  export type MapLandmark = Pick<Landmark, 'id' | 'name' | 'category' | 'zone' | 'description' | 'position' | 'search_aliases'>;

  export interface WalkingGuide {
    id: string;
    name: string;
    note: string;
    points: Vec3Tuple[];
    stops: { index: number; name: string }[];
  }

  const data: {
    bounds: { min: Vec3Tuple; max: Vec3Tuple; north_direction?: [number, number] };
    landmarks: MapLandmark[];
    guides: WalkingGuide[];
    shoupingOutline?: [number, number][];
  };
  export default data;
}
