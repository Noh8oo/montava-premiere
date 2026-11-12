"""Conservative, opt-in flow-compensated alpha filtering; no new AI model."""
import cv2
import numpy as np


class TemporalMatte:
    def __init__(self):
        self.previous_image=None
        self.previous_alpha=None

    def _remember(self,image,alpha):
        self.previous_image=image.copy();self.previous_alpha=alpha.copy()

    def filter(self,bgr,alpha):
        if bgr.dtype!=np.uint8 or alpha.dtype!=np.uint8 or bgr.shape!=(*alpha.shape,3):
            raise ValueError('Temporal matte expects matching uint8 BGR and alpha')
        h,w=alpha.shape;scale=min(1,640/max(h,w));rw=max(16,round(w*scale));rh=max(16,round(h*scale))
        image=cv2.resize(bgr,(rw,rh),interpolation=cv2.INTER_AREA)
        report=dict(changed_pixels=0,trusted_fraction=0.,reset=None)
        if self.previous_image is None or self.previous_image.shape!=image.shape or self.previous_alpha.shape!=alpha.shape:
            self._remember(image,alpha);return alpha.copy(),dict(report,reset='first_frame_or_size_change')
        previous=self.previous_image
        # Cut/reset gating intentionally favors passthrough over ghosting.
        jump=np.max(cv2.absdiff(previous,image),axis=2)
        if np.mean(jump>40)>.65:
            self._remember(image,alpha);return alpha.copy(),dict(report,reset='scene_change')
        old_gray=cv2.cvtColor(previous,cv2.COLOR_BGR2GRAY);gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
        backward=cv2.calcOpticalFlowFarneback(gray,old_gray,None,.5,3,21,3,5,1.2,0)
        forward=cv2.calcOpticalFlowFarneback(old_gray,gray,None,.5,3,21,3,5,1.2,0)
        if not np.isfinite(backward).all() or not np.isfinite(forward).all():
            self._remember(image,alpha);return alpha.copy(),dict(report,reset='invalid_flow')
        yy,xx=np.indices((rh,rw),dtype=np.float32);mx=xx+backward[:,:,0];my=yy+backward[:,:,1]
        returned=cv2.remap(forward,mx,my,cv2.INTER_LINEAR,borderMode=cv2.BORDER_CONSTANT)
        aligned=cv2.remap(previous,mx,my,cv2.INTER_LINEAR,borderMode=cv2.BORDER_CONSTANT)
        consistent=np.linalg.norm(backward+returned,axis=2)<=1.5
        photo=np.max(cv2.absdiff(aligned,image),axis=2)<=15
        trusted=consistent & photo & (mx>=1)&(mx<rw-1)&(my>=1)&(my<rh-1)&(np.linalg.norm(backward,axis=2)<32)
        fraction=float(trusted.mean());report['trusted_fraction']=fraction
        if fraction<.1:
            self._remember(image,alpha);return alpha.copy(),dict(report,reset='low_correspondence')
        full=cv2.resize(backward,(w,h),interpolation=cv2.INTER_LINEAR);full[:,:,0]*=w/rw;full[:,:,1]*=h/rh
        y,x=np.indices((h,w),dtype=np.float32)
        warped=cv2.remap(self.previous_alpha,x+full[:,:,0],y+full[:,:,1],cv2.INTER_LINEAR,borderMode=cv2.BORDER_CONSTANT)
        mask=cv2.resize(trusted.astype(np.uint8),(w,h),interpolation=cv2.INTER_NEAREST).astype(bool)
        # Never carry an opaque old foreground into a new clear background.
        agreement=np.abs(warped.astype(np.int16)-alpha.astype(np.int16))<=51
        uncertain=((alpha>7)&(alpha<248))|((warped>7)&(warped<248))
        # Newly cleared pixels must not inherit residual foreground alpha.
        mask &= agreement & uncertain & (alpha>7)
        blended=np.rint(.75*alpha.astype(np.float32)+.25*warped.astype(np.float32)).astype(np.uint8)
        result=np.where(mask,blended,alpha).astype(np.uint8)
        report['changed_pixels']=int(np.count_nonzero(result!=alpha))
        report['max_alpha_change']=int(np.max(np.abs(result.astype(np.int16)-alpha.astype(np.int16))))
        self._remember(image,result)
        return result,report
