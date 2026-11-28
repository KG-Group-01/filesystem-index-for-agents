%%第1题
M=[93 55 32 120;78 190 65 167;15 75 91 219;300 500 400 0];
Z=M(1:3,1:3)
f=M(1:3,4)
x=M(4,1:3)
A=Z./x
I=eye(3)
L=inv((I-A)-1)
B=I+A+A^2+A^3+A^4+A^5
P=L>=B
A*L-L
det(I-A)
rank(I-A)
trace(I-A)
[V,D]=eig(I-A)
L*f-x'
%%第2题
a=0:119;
A=diag(a);
B=ones(120);
C=A+B
%%第3题
n=200;
a=0;
for i=1:n
    a=a+1/(2*i-1);
end
disp(a)
%%第4题
s=0;
for n=1:500
    s=s+n;
    if s>=2000
        n
        break
    end
end
%%第5题
for i=2:1000
    a=strlength(num2str(i));
    if mod(i^2-i,10^a)==0
        i
    end
end
%%第6题
A=[2,3];
B=[3,-1];
C=[-3,4];
syms x y
s1=sqrt((A(1)-x)^2+(A(2)-y)^2);
s2=sqrt((B(1)-x)^2+(B(2)-y)^2);
s3=sqrt((C(1)-x)^2+(C(2)-y)^2);
eqn1=s1-s2==0;
eqn2=s2-s3==0;
eqns=[eqn1 eqn2];
M=solve(eqns,[x,y]);
X=M.x;
Y=M.y;
round(X,2)
round(Y,2)