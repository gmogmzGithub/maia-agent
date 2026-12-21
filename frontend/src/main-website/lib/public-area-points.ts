// Approximate public area references from GeoNames (CC BY) and OpenStreetMap
// contributors (ODbL). Keys contain state, municipality, and optional neighborhood.
const areaPoints: Record<string, string> = {
  "jalisco|arandas|santiaguito de velazquez": "20.725,-102.237",
  "jalisco|el salto|las pintitas centro": "20.559,-103.306",
  "jalisco|el salto|minerales": "20.554,-103.304",
  "jalisco|el salto|parques del castillo": "20.523,-103.242",
  "jalisco|guadalajara|alamo industrial": "20.627,-103.332",
  "jalisco|guadalajara|americana": "20.672,-103.364",
  "jalisco|guadalajara|arcos vallarta": "20.673,-103.381",
  "jalisco|guadalajara|centro": "20.678,-103.336",
  "jalisco|guadalajara|independencia": "20.704,-103.329",
  "jalisco|guadalajara|jardines alcalde": "20.707,-103.341",
  "jalisco|guadalajara|jardines del bosque": "20.663,-103.385",
  "jalisco|guadalajara|la normal": "20.696,-103.350",
  "jalisco|guadalajara|mexicaltzingo": "20.667,-103.351",
  "jalisco|guadalajara|providencia": "20.698,-103.381",
  "jalisco|guadalajara|san juan de dios": "20.676,-103.341",
  "jalisco|jalostotitlan|centro": "21.166,-102.468",
  "jalisco|lagos de moreno|el puesto": "21.625,-101.965",
  "jalisco|puerto vallarta|las glorias": "20.633,-105.233",
  "jalisco|puerto vallarta|marina vallarta": "20.664,-105.253",
  "jalisco|puerto vallarta|versalles": "20.635,-105.228",
  "jalisco|puerto vallarta|zona hotelera norte": "20.653,-105.242",
  "jalisco|san juan de los lagos|mezquitic de la magdalena": "21.221,-102.305",
  "jalisco|san pedro tlaquepaque": "20.641,-103.312",
  "jalisco|san pedro tlaquepaque|las juntas": "20.607,-103.339",
  "jalisco|tala|san isidro mazatepec": "20.523,-103.612",
  "jalisco|tapalpa|el salto": "19.968,-103.768",
  "jalisco|tapalpa|las piedrotas": "19.978,-103.780",
  "jalisco|tepatitlan de morelos|capilla de guadalupe": "20.827,-102.592",
  "jalisco|tepatitlan de morelos|centro": "20.815,-102.759",
  "jalisco|tlajomulco de zuniga|bosques de santa anita": "20.569,-103.487",
  "jalisco|tlajomulco de zuniga|chulavista": "20.503,-103.364",
  "jalisco|tlajomulco de zuniga|el cielo country club": "20.590,-103.475",
  "jalisco|tlajomulco de zuniga|hacienda santa fe": "20.518,-103.379",
  "jalisco|tlajomulco de zuniga|lomas del mirador": "20.502,-103.356",
  "jalisco|tlajomulco de zuniga|santa cruz del valle": "20.547,-103.336",
  "jalisco|tonala|centro": "20.624,-103.242",
  "jalisco|tonala|santa paula": "20.634,-103.220",
  "jalisco|tuxcueca|san luis soyatlan": "20.198,-103.307",
  "jalisco|zapopan|ciudad granja": "20.681,-103.449",
  "jalisco|zapopan|jardines del sol": "20.649,-103.413",
  "jalisco|zapopan|jardines del valle": "20.749,-103.433",
  "jalisco|zapopan|las aguilas": "20.627,-103.414",
  "jalisco|zapopan|las canadas": "20.777,-103.372",
  "jalisco|zapopan|puerta de hierro": "20.718,-103.419",
  "jalisco|zapopan|santa ana tepetitlan": "20.622,-103.456",
  "jalisco|zapopan|vallarta camichines": "20.696,-103.455",
  "nayarit|bahia de banderas|nuevo nayarit": "20.702,-105.294",
};

export function publicAreaPoint({ state, municipality, neighborhood }: {
  state: string;
  municipality: string;
  neighborhood: string;
}) {
  const [region, city, district] = [state, municipality, neighborhood].map(
    (name) => name.trim().toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, ""),
  );
  const cityKey = `${region}|${city}`;
  const areaPoint = areaPoints[`${cityKey}|${district}`];
  if (areaPoint) return { coordinates: areaPoint, municipality: false };

  const cityPoint = areaPoints[cityKey];
  return cityPoint ? { coordinates: cityPoint, municipality: true } : null;
}
