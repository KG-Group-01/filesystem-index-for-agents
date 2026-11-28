%第一题
x=linspace(1000,1,20)
x1=x(1,10)
x2=x(1:10)
x3=x(16:20)
x4=x(2:2:20)
x5=rot90(x,2)
%%
x=linspace(1000,1,20)
x1=x(10)
x2=[];
for i=1:10
    x2(i)=x(i);
end
x2
x3=[];
for i=1:5
    x3(i)=x(i+15);
end
x3
x4=[];
for i=1:10
    x4(i)=x(2*i);
end
x4
x5=rot90(x,2)


%第二题
A=1:9999;
for i=5001:9999
    if mod(A(i),17)==0
        disp(i)
    end
end
%%
A=1:9999;
for i=5001:9999
    if mod(i,17)==0
        i
    end
end

%第三题
y=[-4,4];
x0=0*y;
plot(x0,y);
hold on
fplot(@(x)(sin(x)+cos(x)),[-pi,pi],"-.","Color","r")
text(0,3,'基准线')
title('函数')
%%
syms x
f=sin(x)+cos(x);
fplot(f,[-pi,pi],'-.r')
hold on;
title('函数');
y=-2:2;
x=0.*y;
plot(x,y)

%第四题
x=linspace(0,2*pi,1000000);
y1=sin(x+1);
y2=cos(x)+1;
p=plot(x,y1,x,y2);
p(1).LineStyle='-';
p(1).Color='r';
p(2).LineStyle='--';
p(2).Color='g';
[p.LineWidth]=deal(2);
legend('正弦曲线','余弦曲线')
%%
x=linspace(0,2*pi,500);
y1=sin(x+1);
y2=cos(x)+1;
plot(x,y1,'-r','linewidth',2),hold on
plot(x,y2,'--g','linewidth',2)
legend('正弦曲线','余弦曲线')

%第五题
t=linspace(1,10,10000);
x=3.*t.*sin(t);
y=3.*t.*cos(t);
Z=t;
plot3(x,y,Z)
%%
t=1:0.02:10;
x=3*t.*sin(t);
y=3*t.*cos(t);
z=t;
plot3(x,y,z)

%第六题
[x,y]=meshgrid(0:0.1:6,0:0.1:6);
Z=exp(-((x-3).^2+(y-3).^2));
subplot(1,2,1),mesh(x,y,Z);
subplot(1,2,2),surf(x,y,Z);
%%
[x,y]=meshgrid(0:0.001:6,0:0.001:6);
z=exp(-(x-3).^2-(y-3).^2);
mesh(x,y,z)

%第七题
i=0;
for x=100:200
     if mod(x,31)==0
        i=i+1;
        while i==2
            disp(x)
            break
        end
    end
end
%%
n=100;
while n<=162
    if mod(n,31)==0
        n
    end
    n=n+1;
end

%第八题
sum_i=0;
for i=0:1000
    xi=0.3^i;
    sum_i=sum_i+xi;
end
disp(sum_i)
%%
s=[];
for i=1:1001
    s(i)=0.3^(i-1);
end
S=sum(s)

%第九题
a=input('输入第一个数');
b=input('输入第二个数');
c=input('输入第三个数');
d=input('输入第四个数');
e=input('输入第五个数');
x=[a,b,c,d,e];
y=sort(x(1,:))
%%
a=input('请输入5个整数组成的向量： ');
a=sort(a)

%第十题
x=input('输入一个数');
y=num2str(x);
l=length(y);
disp([num2str(x),'是',num2str(l),'位数'])
%%
a=input('请输入1个整数： ');
a=num2str(a);
[m,n]=size(a)

%第十一题
a=input('输入a');
n=input('输入n');
a_=num2str(a);
s=0;
for i=1:n
    s=s+str2num(repmat(a_,1,i));
end
disp(s)
%%
A=input('请输入二维向量： ');
a=num2str(A(1));n=A(2);
s=[];
for i=1:n
    t=repmat(a,1,i);
    s(i)=str2num(t);
end
qiuhe=sum(s)

%第十二题
sum_s=0;
for i=1:10000000
    if 1/i>=0.000001
        sum_s=sum_s+1/i;
    else
        disp(sum_s)
        break
    end
end
%%
s=0;
for n=1:1000000
    s=s+1./n;
end
s

%第十三题
n=input('输入一个数');
x=2^n;
y=num2str(x);
m=length(y);
sum_n=0;
for i=1:m
    sum_n=sum_n+str2num(y(1,i));
end
disp(sum_n)
n=input('请输入一个整数： ');
a=2^n;
a=num2str(a);w=width(a);
s=[];
for i=1:w
    s(i)=str2num(a(i));
end
b=sum(s)

%第十四题
x1=input('输入第一个数');
x2=input('输入第二个数');
x3=input('输入第三个数');
x4=input('输入第四个数');
x5=input('输入第五个数');
x6=input('输入第六个数');
x7=input('输入第七个数');
x8=input('输入第八个数');
x9=input('输入第九个数');
x10=input('输入第十个数');
X=[x1,x2,x3,x4,x5,x6,x7,x8,x9,x10];
n=0;
for i=1:10
    if mod(X(i),7)==0
        disp(X(i))
        break
    end
end
for i=1:10
    if mod(X(i),7)==0
        n=n+1;
    end
end
if n==0
    disp('not exist')
end
%%
A=input('请输入10个整数组成的向量： ');
B=[];
for i=1:10
    if mod(A(i),7)==0
        B(i)=1;
        A(i)
        break
    else
        B(i)=0;
    end
end
if B==zeros
    disp('not exist')
end

%第十五题
x=input('输入一个大于4的奇数x');
x0=[1;0];
x_0=1;
x1=repmat(x0,1,x-1);
x2=repmat(x_0,1,x-1);
x3=repmat(x_0,x,1);
X=repmat(x1,(x-1)/2,1);
Y=[X;x2];
E=[x3,Y];
%%
x=input('请输入1个大于等于4的正奇数： ');
A=ones(x,1);
B=[];
for i=1:x
    if mod(i,2)==1
        B(i,:)=ones(1,x-1);
    else
        B(i,:)=zeros(1,x-1);
    end
end
E=[A B]
%第15题函数详见函数文件juzhen.m与juzhen_.m

%第十六题
x=input('输入月收入');
y=0;
if x<=800
    y=y+0;
elseif 800<x && x<=2000
    y=y+(x-800)*0.05;
elseif 2000<x && x<=5000
    y=y+(2000-800)*0.05+(x-2000)*0.1;
elseif 5000<x && x<=10000
    y=y+(2000-800)*0.05+(5000-2000)*0.1+(x-5000)*0.2;
elseif 10000<x && x<=100000
    y=y+(2000-800)*0.05+(5000-2000)*0.1+(10000-5000)*0.2+(x-10000)*0.3;
elseif x>100000
    y=y+(2000-800)*0.05+(5000-2000)*0.1+(10000-5000)*0.2+(100000-10000)*0.3+(x-100000)*0.4;
end
disp(y)
%第16题详见函数文件suodeshui.m

%第十七题
syms x
y=log(x)/(x^2);
y1=diff(y,x,1)
y2=diff(y,x,2)
L=limit(y2,x,1.5)
%%
syms x
y=log(x)/x^2;
f1=diff(y,x)
f2=diff(f1,x)
a=subs(f2,x,1.5)

%第十八题
%（1）
syms t x
f1=(1+t/x)^(3*x);
L1=limit(f1,x,inf)
%（2）
syms x
f2=1/x;
L2=limit(f2,x,0,'right')
%%
syms x t
f1=(1+t/x)^(3*x);
a=limit(f1,x,inf)
f2=1/x;
b=limit(f2,x,0,'right')

%第十九题
H=[-2,0,0,0,0;0,-2,0,0,0;0,0,-6,0,0;0,0,0,-8,0;0,0,0,0,-4];
f=[8,2,3,1,2];
A=[1,1,1,1,1;1,2,2,1,5;2,1,6,0,0;0,0,1,1,5];
UB=[99,99,99,99,99];
LB=[0,0,0,0,0];
b=[400,800,200,200];
[x,fval]=quadprog(H,f,A,b,[],[],LB,UB);
z=-fval
%%
H=[2 0 0 0 0;0 2 0 0 0;0 0 6 0 0; 0 0 0 8 0;0 0 0 0 4];
f=[8 2 3 1 2];
A=[1 1 1 1 1;1 2 2 1 5;2 1 6 0 0;0 0 1 1 5];
b=[400 800 200 200];
[x,fval]=quadprog(H,-f,A,b,[],[],[0 0 0 0 0],[99 99 99 99 99])
z=-fval

%第20题
clc,clear
X=xlsread('2018年.xlsx');
[m,n]=size(X);
Y=[];
k=1/log(n);
a=max(max(X));
b=min(min(X));
for i=1:m
    for j=1:n
        if j==1||j==25||j==26||j==27
        Y(i,j)=(a-X(i,j))/(a-b);
        else
        Y(i,j)=(X(i,j)-b)/(a-b);
        end
    end
end
s1=sum(Y);
s2=repmat(s1,m,1);
s3=Y./s2;
for i=1:m
    for j=1:n
        if s3(i,j)==0
            s3(i,j)=1;
        end
    end
end
E=-log(n)*sum((s3).*log(s3));
e=1-E;
es=sum(e,2);
W=e/es;
R=repmat(W,m,1).*Y;
Q1=max(R);
Q2=min(R);
d1=sum((repmat(Q1,m,1)-R).^2,2).^(1/2);
d2=sum((repmat(Q2,m,1)-R).^2,2).^(1/2);
C=d2./(d1+d2);
%%
A=xlsread('E:\#学习日常\matlab\第7章 matlab在综合评价中的应用\第7章 matlab在综合评价中的应用\2018年.xlsx');
a1=max(A);
a2=min(A);
A1=repmat(a1,30,1);
A2=repmat(a2,30,1);
Y=[];
for j=1:30
    if j==1||j==25||j==26||j==27
        Y(:,j)=(A1(:,j)-A(:,j))./(A1(:,j)-A2(:,j));
    else
        Y(:,j)=(A(:,j)-A2(:,j))./(A1(:,j)-A2(:,j));
    end
end
y1=sum(Y);
Y1=repmat(y1,30,1);
P=Y./Y1;
for i=1:30
    for j=1:30
        if P(i,j)==0
            P(i,j)=1;
        end
    end
end
Q=P.*log(P);
Q1=sum(Q);
E=[];w=[];
for j=1:30
    E(j)=Q1(j)/log(30);
    e=sum(E);
    w(j)=(1-E(j))/e;
end
W=repmat(w,30,1);
R=W.*Y;
rmax=max(R);rmin=min(R);
Rmax=repmat(rmax,30,1);Rmin=repmat(rmin,30,1);
D1=(Rmax-R).^2;d1=(sum(D1,2)).^(1/2);
D2=(R-Rmin).^2;d2=(sum(D2,2)).^(1/2);
C=d2./(d1+d2)










