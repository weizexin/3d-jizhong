import { ChevronLeft, Compass, Footprints, X } from 'lucide-react';
import { getCategoryLabel, getZoneLabel } from '../constants';
import { useIsMobile } from '../hooks/useIsMobile';
import { useAppStore } from '../store/useAppStore';
import { campusHref } from '../utils/campusLink';
import { ShareCampusLink } from './ShareCampusLink';

export function LandmarkCard() {
  const isMobile = useIsMobile();
  const landmark = useAppStore((state) => state.selectedLandmark);
  const walkToLandmark = useAppStore((state) => state.walkToLandmark);
  const selectLandmark = useAppStore((state) => state.selectLandmark);
  const setMode = useAppStore((state) => state.setMode);
  const landmarkPanel = useAppStore((state) => state.landmarkPanel);
  const setLandmarkPanel = useAppStore((state) => state.setLandmarkPanel);

  if (!landmark || landmarkPanel !== 'detail') return null;

  const close = () => setLandmarkPanel('none');
  const handleFly = () => {
    setMode('orbit');
    selectLandmark(landmark);
    if (isMobile) close();
  };
  const handleWalk = () => {
    walkToLandmark(landmark);
    if (isMobile) close();
  };

  return (
    <>
      {isMobile ? <div className="atlas-panel-backdrop" onClick={close} aria-hidden="true" /> : null}
      <aside className={`atlas-surface atlas-landmark-panel atlas-landmark-detail ${isMobile ? 'is-mobile' : ''}`} aria-labelledby="atlas-landmark-title">
        <div className="atlas-panel-heading">
          <div>
            <p className="atlas-panel-note">{getCategoryLabel(landmark.category)} · {getZoneLabel(landmark.zone)}</p>
            <h2 id="atlas-landmark-title">{landmark.name}</h2>
          </div>
          <button type="button" className="atlas-button atlas-icon-button" onClick={close} aria-label="关闭地标详情">
            <X size={17} aria-hidden="true" />
          </button>
        </div>
        <p className="atlas-landmark-description jz-scroll jz-sheet-scroll">{landmark.description}</p>
        <div className="atlas-detail-actions">
          {landmark.walk_pos ? (
            <button type="button" className="atlas-button atlas-primary-button" onClick={handleWalk}>
              <Footprints size={16} aria-hidden="true" /> 从这里开始走
            </button>
          ) : null}
          <button type="button" className="atlas-button" onClick={handleFly}>
            <Compass size={16} aria-hidden="true" /> 查看机位
          </button>
          <ShareCampusLink label="分享地标" href={() => campusHref({ place: landmark.id })} />
          <button type="button" className="atlas-button atlas-icon-button" onClick={() => setLandmarkPanel('landmarks')} aria-label="返回地标列表" title="返回地标列表">
            <ChevronLeft size={17} aria-hidden="true" />
          </button>
        </div>
      </aside>
    </>
  );
}
