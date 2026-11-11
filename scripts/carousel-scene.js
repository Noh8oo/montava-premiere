import * as THREE from './three.module.js';

const config=await (await fetch('/config.json')).json();
const renderer=new THREE.WebGLRenderer({alpha:true,antialias:true,preserveDrawingBuffer:true});
renderer.setPixelRatio(1);renderer.setSize(config.width,config.height);renderer.setClearColor(0x000000,0);
renderer.outputColorSpace=THREE.SRGBColorSpace;
document.body.appendChild(renderer.domElement);
const scene=new THREE.Scene(),group=new THREE.Group();scene.add(group);
const camera=new THREE.PerspectiveCamera(42,config.width/config.height,.1,150);
const loader=new THREE.TextureLoader();
const textures=await Promise.all(config.images.map(image=>loader.loadAsync('/'+image)));
const materials=[];
const count=textures.length,spacing=config.spacing||1,cardScale=config.card_scale||1;
textures.forEach((texture,index)=>{
    texture.colorSpace=THREE.SRGBColorSpace;
    const card=new THREE.Group(),center=index-(count-1)/2,angle=index/count*Math.PI*2;
    const border=new THREE.Mesh(new THREE.BoxGeometry(1.55,1.05,.035),new THREE.MeshBasicMaterial({color:0xf3f0e9}));
    const material=new THREE.MeshBasicMaterial({map:texture,side:THREE.DoubleSide});materials.push(material);
    const picture=new THREE.Mesh(new THREE.PlaneGeometry(1.49,.99),material);
    const reverse=picture.clone();reverse.position.z=-.025;reverse.rotation.y=Math.PI;
    picture.position.z=.025;card.add(border,picture,reverse);
    const columns=Math.ceil(Math.sqrt(count)),col=index%columns-(columns-1)/2,row=Math.floor(index/columns)-(Math.ceil(count/columns)-1)/2;
    switch(config.look){
        case 'ring':card.position.set(Math.sin(angle)*1.9,0,Math.cos(angle)*1.9);card.rotation.y=angle;break;
        case 'cover_flow':card.position.set(center*1.15,0,-Math.abs(center)*.25);card.rotation.y=-Math.sign(center)*.45;break;
        case 'fan':card.position.set(center*.85,-Math.abs(center)*.18,-Math.abs(center)*.12);card.rotation.z=-center*.16;break;
        case 'helix':card.position.set(Math.sin(angle)*1.7,center*.45,Math.cos(angle)*1.7);card.rotation.y=angle;break;
        case 'vertical_ring':card.position.set(0,Math.sin(angle)*1.65,Math.cos(angle)*1.65);card.rotation.x=-angle;break;
        case 'cylinder':{
            const around=Math.ceil(count/2),a=(index%around)/around*Math.PI*2;
            card.position.set(Math.sin(a)*1.9,(Math.floor(index/around)-.5)*1.2,Math.cos(a)*1.9);card.rotation.y=a;break;
        }
        case 'grid':card.position.set(col*1.7,-row*1.2,0);break;
        case 'wall':card.position.set(col*1.65+(Math.floor(index/columns)%2)*.35,-row*1.2,-Math.abs(col)*.12);card.rotation.y=-col*.12;break;
        case 'wave':card.position.set(center*1.15,Math.sin(index*1.1)*.5,Math.cos(index*1.1)*.25);card.rotation.z=Math.cos(index)*.08;break;
        case 'tunnel':card.position.set(Math.sin(index*Math.PI/2)*.8,Math.cos(index*Math.PI/2)*.5,-index*.85);card.rotation.z=index*.15;break;
        case 'stack':card.position.set(center*.25,center*.16,center*.1);card.rotation.z=center*.07;break;
        case 'deck':card.position.set(center*.52,Math.sin(center)*.1,-Math.abs(center)*.12);card.rotation.y=center*.14;break;
        case 'arc':{
            const a=center/Math.max(1,count-1)*Math.PI*.8;
            card.position.set(Math.sin(a)*2.7,(Math.cos(a)-1)*1.4,0);card.rotation.z=-a*.3;break;
        }
        case 'spiral':{
            const a=index*.9,r=.6+index*.24;
            card.position.set(Math.sin(a)*r,Math.cos(a)*r*.6,-index*.14);card.rotation.z=a*.1;break;
        }
        case 'ribbon':card.position.set(center*.95,Math.sin(index*.8)*.65,Math.cos(index*.8)*.4);card.rotation.set(Math.sin(index)*.18,Math.cos(index)*.3,0);break;
        case 'ticker':card.position.set(center*1.7,0,0);break;
        default:throw Error('Unknown carousel layout');
    }
    card.position.multiplyScalar(spacing);card.scale.setScalar(cardScale);group.add(card);
});
const bounds=new THREE.Box3().setFromObject(group),center=bounds.getCenter(new THREE.Vector3()),size=bounds.getSize(new THREE.Vector3());
group.children.forEach(card=>card.position.sub(center));
const tangent=Math.tan(THREE.MathUtils.degToRad(camera.fov/2));
const distance=Math.max(4,size.y/(2*tangent),size.x/(2*tangent*camera.aspect))*1.18+size.z/2;
camera.far=Math.max(150,distance*4);camera.updateProjectionMatrix();
const videoCards=(config.video_cards||[]).map(card=>({...card,lastFrame:0}));
window.drawFrame=async fraction=>{
    const frame=Math.min(config.frames-1,Math.max(0,Math.round(fraction*config.frames)));
    await Promise.all(videoCards.map(async card=>{
        if(card.lastFrame===frame)return;
        const texture=await loader.loadAsync('/'+card.frames[frame]);texture.colorSpace=THREE.SRGBColorSpace;
        const material=materials[card.index],old=material.map;material.map=texture;old.dispose();card.lastFrame=frame;
    }));
    group.rotation.set(0,0,0);group.position.set(0,0,0);
    const mode=config.camera||'auto',phase=fraction*Math.PI*2;
    camera.position.set(0,.2,distance);
    if(mode==='auto'){
        if(['ring','cylinder','helix'].includes(config.look))group.rotation.y=phase;
        else if(config.look==='vertical_ring')group.rotation.x=phase;
        else if(config.look==='ticker')group.position.x=Math.sin(phase)*.6;
        else{group.rotation.y=Math.sin(phase)*.16;group.rotation.x=Math.sin(phase)*.035;}
    }else if(mode==='orbit')camera.position.set(Math.sin(phase)*distance*.25,Math.cos(phase)*distance*.08,distance);
    else if(mode==='push_in')camera.position.z=distance*(1-.22*fraction);
    else if(mode==='pull_out')camera.position.z=distance*(.78+.22*fraction);
    camera.lookAt(0,0,0);renderer.render(scene,camera);
};
await window.drawFrame(0);window.carouselReady=true;
