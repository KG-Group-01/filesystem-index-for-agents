%% 1
x=[1:50:1000];
x1=x(10)
x2=x(1:10)
x3=x(16:20)
x4=x(2:2:20)
x5=fliplr(x)

%% 2
A=[1:9999];
B=[];
for i=1:9999
    if A(i)>5000 && mod(A(i),17)==0
        B=[B,A(i)];
    end
end
B

%% 3
x=-pi:0.05:pi;
y1=sin(x)+cos(x);
plot(x,y,':r',0,y2,'k')
title('函数');

%% 4
x=0:0.01:2*pi;
y1=sin(x+1);
p1=plot(x,y1,'-r','linewidth',2),hold on
y2=cos(x)+1;
p2=plot(x,y2,'--g','linewidth',2)
legend([p1,p2],{'正弦函数','余弦函数'});

%% 5
t=1:0.01:10;
x=3.*t.*sin(t);
y=3.*t.*cos(t);
z=t;
plot3(x,y,z)
grid on;

%% 6
[x,y]=meshgrid(0:0.1:6,0:0.1:6);
Z=exp(-((x-3).^2+(y-3.^2)));
subplot(2,1,1),mesh(x,y,Z)
subplot(2,1,2),surf(x,y,Z)

%% 7
i=0;
for x=100:200
    while mod(x,31)==0
        i=i+1;
        if i==2
            disp(['第二个数是',num2str(x)])
        end
        break
    end
end
%% 8
S=0;
for i=0:1000
    S=S+0.3^i;
end
S

%% 9
a=input('请输入第一个整数');
b=input('请输入第二个整数');
c=input('请输入第三个整数');
d=input('请输入第四个整数');
e=input('请输入第五个整数');
A=[a b c d e];
B=sort(A)

%% 10
a=input('请输入一个整数');
if rem(a,1)~=0
    disp('请输入整数')
end
if rem(a,1)==0
    b=num2str(a);
end
b=str2num(b');
c=size(b,1)

%% 11
a=input('请输入一个数字');
n=input('请输入一个整数');
b=0;
sum1=0;
for i=0:n-1
    b=b+a*10^i;
    sum1=sum1+b
end
sum1

%% 12
sum12=0;
for i=1:1000000
    sum12=sum12+1/i;
end
sum12

%% 13
sum13()

%% 14
A=input('请输入十个整数');
for i=1:10
    if mod(A(i),7)==0
        A(i)
        break
    end
     if mod(A(10),7)~=0
         disp('not exist')
         break
     end
end

%% 15
x=input('请输入一个奇数')
A=sum(eye(x));
B=sum(zeros(x));
B(1)=1;
C=repmat(B,(x-3)/2,1);
if x>4
    D=[A;C;A;C;A]
end
    
%% 16
x=input('输入月收入');
if x<=800
    y=0
elseif x>800 && x<=2000
    y=(x-800)*0.05
elseif x>2000 && x<=5000
    y=(2000-800)*0.05+(x-2000)*0.1
elseif x>5000 && x<=10000
    y=(2000-800)*0.05+(5000-2000)*0.1+(x-5000)*0.2
else
    y=(2000-800)*0.05+(5000-2000)*0.1+(10000-5000)*0.2+(x-10000)*0.4
end

%% 17
syms x;
y=log(x)/x^2;
f1=diff(y,x)
f2=diff(y,x,2)
a=subs(f2,'1.5');
eval(a)

%% 18
syms x t;
f=(1+t/x)^(3*x);
ans1=limit(f,x,inf)

syms x;
f=1/x;
ans2=limit(f,x,0,'right')

%% 19
