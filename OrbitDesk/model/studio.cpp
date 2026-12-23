// Orbit Desk | orthographic studio render for the two community enclosures.
// Each surface is intersected in (x,y,z) at subpixel centers along -Z.  The
// lathe normals and the studio cards supply the metal and polymer highlights.
// The black display is left empty for the app's independent 490:192 viewport.
// No photo, font, texture file, graphics driver or network is needed.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <wincodec.h>
#include <wrl/client.h>
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <stdexcept>
#include <vector>
using Microsoft::WRL::ComPtr;
namespace orbit {
constexpr int w=800, h=800, aa=4;
constexpr double pi=3.14159265358979323846;
double sq(double x){return x*x;}
double sat(double x){return std::clamp(x,0.,1.);}
double smooth(double a,double b,double x){
    const double u=sat((x-a)/(b-a));return u*u*(3.-2.*u);
}
double lobe(double x,double center,double spread){return std::exp(-sq((x-center)/spread));}
struct V {
    double x=0,y=0,z=0;
    V operator*(double k) const {return {x*k,y*k,z*k};}
    V operator+(V v) const {return {x+v.x,y+v.y,z+v.z};}
    double dot(V v) const {return x*v.x+y*v.y+z*v.z;}
    V unit() const {return *this*(1/std::sqrt(std::max(1.e-14,dot(*this))));}
};
V mono(double k){return {k,k,k};}
V mix(V a,V b,double t){return a*(1.-sat(t))+b*sat(t);}
struct Surface {
    double depth;
    V n;
    V reflection() const {return n*(2*n.z)+V{0,0,-1};}
};
struct Hit {
    V rgb;
    double z=-1e4,a=0;
    void write(double d,V c,double coverage=1.) {
        if(d<z)return;
        z=d;
        const double total=coverage+a*(1-coverage);
        rgb=mix(rgb,c,coverage/total);
        a=total;
    }
};
// A ray against a smooth solid of revolution. dz/dy gives the slope of
// curved shoulders. Elliptical cross sections keep the base shallower.
template<class Profile>
Surface turned(double x,double y,double thickness,Profile profile){
    const double r=profile(y);
    const double dz=std::sqrt(std::max(0.,r*r-x*x))*thickness;
    const double dr=(profile(y+.02)-profile(y-.02))/.04;
    return {dz,V{x,-r*dr,dz/sq(thickness)}.unit()};
}
double head(double y) {
    if(y<94 || y>430)return 0;
    if(y<=278)return 216*std::sqrt(std::max(0.,1-sq((y-278)/184)));
    return 216-30*std::pow((y-278)/152.,1.72);
}
double base(double y) {
    if(y<464 || y>660)return 0;
    if(y<510)return 108+45*std::sqrt(std::max(0.,1-sq((y-510)/46)))+4*std::pow((y-464)/46.,1.10);
    double u=(y-510)/150.;
    // Ease the derivative into the turned shoulder; no seam at y=510.
    return 157+23*(.62*u+1.28*u*u-.90*u*u*u);
}
double grille(double y){
    if(y<656 || y>720)return 0;
    if(y<681)return 180-.12*(y-656);
    return 130.+47.*std::sqrt(std::max(0.,1-sq((y-681)/39)));
}
// Studio: softboxes at both sides, dark flags flanking the lens, ceiling
// sweep and a thin upper rim. The brush is strongest on the two silver parts.
double softboxes(const Surface& p) {
    V r=p.reflection();
    double t=std::atan2(r.x,r.z);
    return .93*lobe(t,-1.77,.61)+1.04*lobe(t,1.92,.57)+.30*lobe(t,.32,.68)
        +.55*lobe(t,-2.82,.48)+.55*lobe(t,2.85,.55);
}
V metal(const Surface& point,bool bright,double height) {
    double cab=softboxes(point);
    V n=point.n;
    const double top=smooth(.55,.93,-n.y);
    const double rim=std::pow(1.-sat(n.z),2.9);
    double v=bright?146+100*cab+25*rim:32+125*cab+17*rim;
    v+=height*(bright?10.:9.);
    v+=lobe(n.y,-.45,.23)*(bright?44:18);
    v=(1.-top)*v+top*(bright?120:54);
    return {v,v+.18,v*1.007};
}
V stripe(double y,bool yellow){
    if(yellow){
        const double light=lobe(y,534,69)*.45 + lobe(y,127,27)*.28;
        return mix({245,193,0},{255,231,139},light);
    }
    const double s=y<430?9+47*lobe(y,120,32)-9*lobe(y,165,21):8+41*lobe(y,502,61);
    return mono(s);
}
double superellipse(double x,double y,double rx,double ry,double e){
    return std::pow(std::pow(std::abs(x)/rx,e)+std::pow(std::abs(y)/ry,e),1./e);
}
void visor(Hit& hit,double x,double y,bool silver){
    // Raised bezel with a shallow shoulder and an inset OLED.
    const double u=superellipse(x,y-283.5,161.5,93.5,2.79);
    if(u>1.1)return;
    const double lift=1.-smooth(.84,1.1,u);
    if(u>1){
        const double f=.73+.27*smooth(1.,1.069,u);
        V color=hit.rgb*f+mono((silver?105:44)*lobe(u,1.03,.012)*sat((290-y)/92.));
        hit.write(239.,color);
        return;
    }
    double lum=10+11*lift+10*smooth(276,380,y)+8*lobe(u,.96,.024);
    if(u>.965)lum+=(silver?80:17)*lobe(u,.988,.013)*(.2+.8*sat((275-y)/90));
    double inside=superellipse(x,y-290,147,61,2.65);
    if(inside<1.042)lum*=smooth(.983,1.036,inside);
    hit.write(246.+lift*4.,mono(lum));
}
void shell(Hit& hit,double x,double y,bool silver){
    const double r=head(y);
    if(r<.001 || std::abs(x)>r)return;
    const Surface p=turned(x,y,.95,head);
    const double bottom=414.2+11.2*sq(x/188.);
    if(y>bottom+2.4)return;
    const double u=std::abs(x)/r;
    const double t=std::atan2(p.n.x,p.n.z);
    const double side=smooth(.77,.96,u);
    const double b=std::min(1.,std::abs(x)/216);
    const double top=1.-smooth(96,205,y);
    const double card=softboxes(p);
    const double upper=std::max(0.,-p.n.y);
    const double white=lobe(t,1.04,.23)*(.35+.65*upper)+lobe(t,-1.06,.18)*(.62-.42*top);
    V body;
    if(silver) {
        body=metal(p,true,upper);
        body=mix(body,mono(248),white*.50+side*.09);
        body=mix(body,mono(96),.50*lobe(p.n.y,-.73,.11));
        body=body+mono(12*lobe(t,.54,.27)+22*lobe(x,3.,76.)*smooth(360.,423.,y));
    }else{
        body=V{221,178,18}*(1-.067*top+.012*card);
        body=mix(body,{255,244,175},.43*white+.21*side+.09*card);
        body=body+mono(25*lobe(p.n.y,-.68,.12)*smooth(.23,.55,b));
        body=body+mono(25*lobe(t,1.29,.15)*top);
        // Soft edge of a reflected overhead card.
        const double sweep=(y-132.)+x*.12-.0067*sq(x);
        if(x<0)body=body+mono(17*smooth(-5.,2.,sweep)*(1.-smooth(0.,37.,sweep))*smooth(28.,133.,-x)*smooth(320.,198.,y));
        body=body+mono(12*smooth(-15,8,y-362)*smooth(130,50,std::abs(x)));
    }
    const double seam=std::abs(x)-(.0009*sq(y-220)+176.5+7.*std::sin((y-113)*.031));
    if(y>141 && y<378){
        body=body*(1.-.1*lobe(seam,0,.98))+mono(11*lobe(seam,-2.,1.15));
    }
    if(std::abs(x)<25.5 && y<245)body=stripe(y,silver);
    if(y>bottom-6.0)body=body*(.78+.19*smooth(bottom-.5,bottom-6.0,y))+mono(11*lobe(y,bottom+.45,.72));
    hit.write(p.depth,body);
    visor(hit,x,y,silver);
}

void rail(Hit& hit,double x,double y){
    // Die-cast hinge plus a transparent, polished U-shaped guard.
    const double q=std::abs(x);
    const double center=217.4+.016*std::max(0.,y-263.);
    if(y>=263 && y<372) {
        const double end=1-smooth(337,373,y);
        const double width=8.+4.6*end;
        const double f=(q-center)/width;
        if(std::abs(f)<1){
            double v=120+105*std::sin(15*f+std::sin(.07*y))*std::cos(3*f)+35*std::sin(y*.23);
            v+=110*lobe(f,.80,.079)+98*lobe(f,-.81,.11)+48*lobe(y,369,1.5);
            hit.write(220,mono(std::clamp(v,20.,252.)),.94);
        }
        const double local=std::hypot((q-223.)/6.6,(y-297)/35.);
        if(local<1.0)hit.write(224,mono(128.+70*std::cos(local*13)+40*std::cos((q-228)*1.7)));
    }
    double u=std::hypot(x/218.8,std::min(0.,y-266)/184.4);
    double distance=(u-1)*196.;
    if(std::abs(distance)>8.2 || y>=328)return;
    if(y>266 && std::abs(distance)>8.-.065*(y-266))return;
    double up=smooth(275,103,y);
    double spec=105+112*up+42*std::sin(.021*x+1.1);
    spec+=55*lobe(distance,6.,1.32)+55*lobe(distance,-4.4,2.1);
    spec-=154*lobe(distance,-1.45,1.05)+78*lobe(distance,2.5,.9);
    spec+=110*lobe(distance,-7.4,.83)+74*lobe(distance,.6,.46);
    hit.write(232,mono(std::clamp(spec,12.,255.)),.92);
}
V button(V c,double x,double y,bool silver) {
    if(std::abs(y-577)>39 || std::abs(std::abs(x)-139.)>24)return c;
    double a=(std::abs(x)-139.4-.109*(y-577))/.356;
    double b=y-577;
    const double d=std::hypot(a,b);
    const double ink=silver?21:16;
    if(d<34.4)c=c*.967+mono(3.);
    if(d>31.6 && d<=34.3)c=mix(c,mono(ink),.91);
    if(d>34.3 && d<35.95)c=mix(c,mono(231.),.54);
    if(x<0){
        // Embossed mic and yoke, measured on the tangent of the housing.
        double mic=std::hypot(a,b-std::clamp(b,-5.,1.));
        if((mic>4.35 && mic<6.95) || (b>0 && d>8.5 && d<11.2) ||
            (std::abs(a)<1.42 && b>9 && b<13))c=mono(ink);
    }else if((d>6.8 && d<9.4 && (b>0 || std::abs(a)>3.7)) ||
        (std::abs(a)<1.53 && b>-10. && b<.5))c=mono(ink);
    return c;
}
void speaker(Hit& hit,double x,double y,bool silver) {
    const double q=std::abs(x);
    if(q>180 || y<405 || y>727)return;
    if(q>=96 && q<126 && y<726 && y>=714 && q<=126-(y-714)*.27)
        hit.write(-220.,mono(22+14*lobe(q,121,3.)));
    if(y<468 && y>411){
        double lip=superellipse(x,y-409,187,62,1.72);
        if(lip<1. && y<465.7+.00006*x*x) {
            double v=17+19*lobe(y,422,25)+16*lobe(q,165,26);
            v+=66*lobe(lip,.993,.010)*smooth(129,182,q);
            hit.write(-10.,mono(v));
        }
    }
    if(y>=464 && y<658.5 && q<base(y)){
        Surface p=turned(x,y,.84,base);
        double u=q/base(y);
        V v=metal(p,silver,1.-u);
        v=v+mono((silver?15.:10.)*lobe(x,-125.,30.));
        if(q<25.5)v=stripe(y,silver);
        // Occlusion from the overhanging chin.
        double shadow=1.-.80*lobe(y,463.,16.+18.*(1-u));
        v=v*shadow+mono(8*lobe(y,490,12)*u);
        v=button(v,x,y,silver);
        if(std::hypot(x,y-508)<4.2)v=mono(4.);
        hit.write(p.depth,v);
    }
    const double g=grille(y);
    if(y>=658.5 && y<=720 && g>.001 && q<g){
        const Surface p=turned(x,y,.9,grille);
        const double s=g*std::asin(x/g)*1.45;
        const double a=std::sin(pi*(s/4.3+y/2.8));
        const double b=std::sin(pi*(s/4.3-y/2.8));
        const double glint=std::pow(sat(.5+.5*a*b),4.);
        const double hilo=std::cos(y*pi*.78);
        const double ambient=.60+.40*sat(p.n.z);
        double v=39+7*a+6*b+26*glint+4*hilo+23*std::pow(1.-sat(p.n.z),.64)+5*softboxes(p);
        v*=ambient*(.79+.21*smooth(720,664,y));
        hit.write(p.depth,mono(v+4));
    }
}
Hit trace(double x,double y,bool silver){
    Hit pixel;
    if(std::abs(x)>232 || y<72 || y>728)return pixel;
    speaker(pixel,x,y,silver);
    shell(pixel,x,y,silver);
    rail(pixel,x,y);
    return pixel;
}
std::vector<BYTE> render(bool silver) {
    std::vector<BYTE> bgra(w*h*4);
    for(int y=0;y<h;y++)for(int x=0;x<w;x++){
        double opacity=0;V accum;
        for(int j=0;j<aa;j++)for(int i=0;i<aa;i++){
            auto sample=trace(x-w*.5+(i+.5)/aa,y+(j+.5)/aa,silver);
            opacity+=sample.a;
            accum=accum+sample.rgb*sample.a;
        }
        if(opacity==0)continue;
        const auto pixel=accum*(1/opacity);
        const auto u8=[](double k){return static_cast<BYTE>(std::clamp(k+.5,0.,255.));};
        BYTE* dest=bgra.data()+4*(y*w+x);
        dest[0]=u8(pixel.z);dest[1]=u8(pixel.y);dest[2]=u8(pixel.x);
        dest[3]=u8(255.*opacity/(aa*aa));
    }
    return bgra;
}

void require(HRESULT hr){
    if(FAILED(hr))throw std::runtime_error("Windows PNG encoder");
}
void save(IWICImagingFactory* factory,const wchar_t* path,bool silver) {
    auto pixels=render(silver);
    ComPtr<IWICStream> stream;
    require(factory->CreateStream(stream.GetAddressOf()));
    require(stream->InitializeFromFilename(path,GENERIC_WRITE));
    ComPtr<IWICBitmapEncoder> encoder;
    require(factory->CreateEncoder(GUID_ContainerFormatPng,nullptr,encoder.GetAddressOf()));
    require(encoder->Initialize(stream.Get(),WICBitmapEncoderNoCache));
    ComPtr<IWICBitmapFrameEncode> frame;
    require(encoder->CreateNewFrame(frame.GetAddressOf(),nullptr));
    require(frame->Initialize(nullptr));
    require(frame->SetSize(w,h));
    auto fmt=GUID_WICPixelFormat32bppBGRA;
    require(frame->SetPixelFormat(&fmt));
    if(fmt!=GUID_WICPixelFormat32bppBGRA)throw std::runtime_error("BGRA not supported");
    require(frame->WritePixels(h,w*4,static_cast<UINT>(pixels.size()),pixels.data()));
    require(frame->Commit());
    require(encoder->Commit());
}
} // namespace orbit
int wmain(int argc,wchar_t** argv){
    if(argc!=3 || FAILED(CoInitializeEx(nullptr,COINIT_MULTITHREADED)))return 2;
    int code=0;
    try{
        ComPtr<IWICImagingFactory> factory;
        orbit::require(CoCreateInstance(CLSID_WICImagingFactory,nullptr,CLSCTX_INPROC_SERVER,IID_PPV_ARGS(factory.GetAddressOf())));
        orbit::save(factory.Get(),argv[1],false);
        orbit::save(factory.Get(),argv[2],true);
    }catch(const std::exception& err){
        std::fprintf(stderr,"%s\n",err.what());code=1;
    }
    CoUninitialize();
    return code;
}
