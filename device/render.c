// Perspective rasterizer for the packed mesh used by the simulator.
#include <stdint.h>
#include <math.h>
#include <stdlib.h>
#define W 320
#define H 136

void rgb565(const uint8_t *src, uint16_t *dst) {
    for(int i=0;i<320*170;i++,src+=3)
        dst[i]=(src[0]>>3<<11)|(src[1]>>2<<5)|(src[2]>>3);
}

typedef struct { float x,y,z,s; } Point;
typedef struct { int offset,n,k; float color[3]; } Part;
static inline float dot(const float *a, float x,float y,float z) {
    return a[0]*x+a[1]*y+a[2]*z;
}
static inline float pos(float v){ return v>0?v:0; }
static inline float low(float a,float b){return a<b?a:b;}
static inline float high(float a,float b){return a>b?a:b;}

int paint(const uint8_t *data, const Part *parts,int count, const float *center,
          const float *r,uint8_t *out) {
    static float depth[W*H];
    static uint8_t gamma[4096];
    if(!gamma[4095]) for(int i=0;i<4096;i++){
        double c=i/4095.;
        gamma[i]=round(255*(c<=.0031308?12.92*c:1.055*pow(c,1/2.4)-.055));
    }
    int total=0;
    for(int p=0;p<count;p++) total+=parts[p].n;
    Point *points=malloc(total*sizeof(Point));
    if(!points)return 0;
    for(int i=0;i<W*H;i++)depth[i]=0;
    float lens=center[4],distance=center[3];
    Point *v=points;
    for(int p=0;p<count;p++){
        const int16_t *xyz=(const int16_t*)(data+parts[p].offset);
        const int8_t *norm=(const int8_t*)(xyz+3*parts[p].n);
        for(int j=0;j<parts[p].n;j++,xyz+=3,norm+=3,v++){
            float x=xyz[0]-center[0],y=xyz[1]-center[1],z=xyz[2]-center[2];
            v->z=1.f/(distance-dot(r+6,x,y,z));
            v->x=dot(r,x,y,z)*v->z;
            v->y=-dot(r+3,x,y,z)*v->z;
            if(fabsf(v->x)*lens>W/2-2)lens=(W/2-2)/fabsf(v->x);
            if(fabsf(v->y)*lens>H/2-2)lens=(H/2-2)/fabsf(v->y);
            x=dot(r,norm[0],norm[1],norm[2])/127.f;
            y=dot(r+3,norm[0],norm[1],norm[2])/127.f;
            z=dot(r+6,norm[0],norm[1],norm[2])/127.f;
            v->s=v->z*(.45f+.57f*pos(-.41f*x+.58f*y+.70f*z)+.12f*pos(.85f*x+.42f*y-.31f*z));
        }
    }
    for(int i=0;i<total;i++){
        points[i].x=points[i].x*lens+W/2;
        points[i].y=points[i].y*lens+H/2;
    }
    v=points;
    for(int p=0;p<count;p++,v+=parts[p-1].n){
        const Part *t=parts+p;
        const uint16_t *ix=(const uint16_t*)(data+t->offset+9*t->n+(t->n&1));
        for(int j=0;j<t->k;j+=3){
            Point a=v[ix[j]],b=v[ix[j+1]],c=v[ix[j+2]];
            float bx=b.x-a.x,by=b.y-a.y,cx=c.x-a.x,cy=c.y-a.y;
            float det=bx*cy-by*cx;
            if(fabsf(det)<.00001f)continue;
            int x0=ceilf(low(a.x,low(b.x,c.x))-.5f),x1=high(a.x,high(b.x,c.x))-.5f;
            int y0=ceilf(low(a.y,low(b.y,c.y))-.5f),y1=high(a.y,high(b.y,c.y))-.5f;
            for(int y=y0;y<=y1;y++)for(int x=x0;x<=x1;x++){
                float u=((x+.5f-a.x)*cy-(y+.5f-a.y)*cx)/det;
                float l=(bx*(y+.5f-a.y)-by*(x+.5f-a.x))/det,w=1-u-l;
                if(u<0||l<0||w<0)continue;
                float z=w*a.z+u*b.z+l*c.z;
                int i=y*W+x;
                if(i<0||i>=W*H||z<depth[i])continue;
                depth[i]=z;
                float light=(w*a.s+u*b.s+l*c.s)*4095.f/z;
                for(int k=0;k<3;k++)out[4*i+k]=gamma[(int)low(4095.f,t->color[k]*light+.5f)];
                out[4*i+3]=255;
            }
        }
    }
    free(points);
    return 1;
}
