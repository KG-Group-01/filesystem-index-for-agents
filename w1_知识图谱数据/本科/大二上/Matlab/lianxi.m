c=[2 3 1]
A=[1,4,2;3,2,0]
b=[8;6]
lb=zeros(3,1)
[x,fval]=linprog(c,-A,-b,[],[],lb)
%%
%非线性规划
H=[4,-4;-4,8]
f=[-6 -3]
A=[1,1;4,1]
b=[3,9]
[x,fval]=quadprog(H,f,A,b,[],[],zeros(2,1))
%%
[x.fval]=fmincon('funa',rand(2,1),[],[],[],[],zeros(2,1),[],'funb',optimset)
%%
%习题1
c=[1 1 1 1 1 1]
A=[1 0 0 0 0 1;1 1 0 0 0 0;0 1 1 0 0 0;0 0 1 1 0 0;0 0 0 1 1 0;0 0 0 0 1 1]
b=[60;70;60;50;20;30]
lb=zeros(6,1)
[x,fval]=linprog(c,-A,-b,[],[],lb)
%%
%习题2
c=[3100 3800 3500 2850 3100 3800 3500 2850 3100 3800 3500 2850]
a1=diag([1,1,1,1])
a2=[a1 a1 a1]
a3=zeros(3,12)
a4=[480 650 580 390]
a3(1,1:4)=a4
a3(2,5:8)=a4
a3(3,9:12)=a4
a5=zeros(3,12)
a5(1,1:4)=[1 1 1 1]
a5(2,5:8)=[1 1 1 1]
a5(3,9:12)=[1 1 1 1]
A=[a2;a3;a5]
b=[18;15;23;12;6800;8700;5300;10;16;8]
aeq=[ones(1,4)*8 ones(1,4)*-5 zeros(1,4);zeros(1,4) ones(1,4) ones(1,4)*-2]
beq=zeros(2,1)
lb=zeros(12,1)
[x,fval]=linprog(-c,A,b,aeq,beq,lb)
reshape(x,4,3)'
%%
%习题4
clear,clc
c=[1 1 1 1 1 1]
intcon=[1:6]
A=[1 1 1 0 0 0;0 1 0 1 0 0;0 0 1 0 1 0;0 0 0 1 0 1;0 0 0 0 1 1;0 1 0 1 0 1]
b=c
aeq=[1 0 0 0 0 0]
beq=[1]
lb=[0 0 0 0 0 0]
ub=c
[x fval]=intlinprog(c,intcon,-A,-b,aeq,beq,lb,ub)