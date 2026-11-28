%% 第1题请使用脚本文件编程求级数和(1/2*i)-1,其中i=1至200
s=0;
for i=1:200
    s=s+1/(2*i-1);
end
disp(s)
%% 第1题函数文件件qiuhe
%% 第2题编程求1+2+…n的和大于2000的最小自然数n？
clear,clc
s=0;
for i=1:2000
    s=s+i;
    if s>2000
        break
    end
end
disp(i)
%% 第3题求同构数，如果一个数出现在它平方的右侧，则称为同构数，例如5^2=25,25^2=625,则5 和25均为同构数，求[2,1000]内所有同构数；
clear,clc
for i=2:9
    if i==mod(i*i,10)
        disp(i)
    end
end
for i=10:99
    if i==mod(i*i,100)
        disp(i)
    end
end
for i=100:999
    if i==mod(i*i,1000)
        disp(i)
    end
end
if 1000==mod(1000*1000,10000)
    disp(1000)
end
%% 第4题求圆的圆心
clear,clc
A=[2 3];
B=[3 -1];
C=[-3 4];
syms x y
s1=(A(1)-x)^2+(A(2)-y)^2;%求半径的平方
s2=(B(1)-x)^2+(B(2)-y)^2;
s3=(C(1)-x)^2+(C(2)-y)^2;
eq1=s1-s2==0;%构造方程
eq2=s2-s3==0;
[x,y]=solve(eq1,eq2);
x=vpa(x,2)%保留2位有效数字
y=vpa(y,2)
%% 第5题见jiaogu函数
%% 第6题见Score文件
%% 第9周随堂练习1和2题
%% 1.求a的数组平方和矩阵平方
a=[1,2,3;4,5,6;7,8,9]
b=a.*a
c=a^2
%% 2.求方程的解
clear,clc
syms x y
eq1=x^2+y^2-1;
eq2=x*y-2;
[x,y]=solve(eq1,eq2);
x1=double(x)
y1=double(y)

