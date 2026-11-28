%%数据预处理
m1=max(A(:,1));
m2=max(A(:,2));
m3=min(A(:,1));
m4=min(A(:,2));
C=[];
C=[C,(A(:,1)-m3)./(m1-m3)];
C=[C,(A(:,2)-m4)./(m2-m4)];
A=table2array(A);
for i=1:7284
    if B(i,5)==1
        B(i,5)=0;
    end
end
for j=1:31
    for x=
for x=2:7277
    for i=1:7
        if B(x,5)==2&&B(x+i,5)==2&&B(x-1,5)==0&&ismember(0,B(x:x+i,5))==0
            B1(x,5)=0;
            B1(x+i,5)=i;
        elseif B(x,5)==2&&B(x-1,5)==0&&B(x+1,5)==0
            B1(x,5)=0;
        end
    end
end
for x=2:7277
    for i=1:7
        if C(x,5)==1&&C(x+i,5)==1&&C(x-1,5)==0&&ismember(0,C(x:x+i,5))==0
            C1(x,5)=0;
            C1(x+i,5)=i;
        elseif C(x,5)==1&&C(x-1,5)==0&&C(x+1,5)==0
            C1(x,5)=0;
        end
    end
end
A=[A,C1(:,5),B1(:,5)]; 
%%
%计算结果
P11=2.0708811398786;
P12=0.742492398274473;
P21=0.659146350193828;
P22=1.53096015289118;
A=table2array(A)
for i=1:31
    for x=1:7284
        if A(x,1)==i
            if A(x,4)==1&&A(x,5)==1
                A(x,17)=P12;
                A(x,18)=-P21;
            elseif A(x,4)==1&&A(x,5)==2
                A(x,17)=-P22;
                A(x,18)=P11;
            elseif A(x,4)==2&&A(x,5)==1
                A(x,17)=P11;
                A(x,18)=-P22;
            else
                A(x,17)=-P21;
                A(x,18)=P12;
            end
        end
    end
end
for j=6:7
    for x=1:7284
        if A(x,j)==1
            A(x,17)=A(x,17)*2;%破发10%
        end
    end
end
for j=8:9
    for x=1:7284
        if A(x,j)==1
            A(x,18)=A(x,18)*2;
        end
    end
end
for x=1:7284
    if A(x,10)==1
        A(x,17)=A(x,17)*4;%赛点20%
    elseif A(x,10)==2
        A(x,18)=A(x,18)*4;
    end
end
for x=1:7284
    if A(x,15)==0
        A(x,17)=A(x,17);
    else
        A(x,17)=A(x,17)*(1+A(x,15)/30);%连胜
    end
end
for x=1:7284
    if A(x,16)==0
        A(x,18)=A(x,18);
    else
        A(x,18)=A(x,18)*(1+A(x,16)/30);
    end
end
A(:,17)=A(:,17)-A(:,11)*0.01+A(:,13);
A(:,18)=A(:,18)-A(:,12)*0.01+A(:,14);
C=[];
for i=1:31
    B=[];
    for x=1:7284
        if A(x,1)==i
            B=[B;A(x,:)];
        end
    end
    C=[C;cumsum(B)];
end
M=[A(:,1),A(:,5),C(:,17),C(:,18)];
F=[];
for i=1:31
    X=[];
    for x=1:7284
        if M(x,1)==i
            X=[X,x];
        end
    end
    ma=max(X);
    F=[F;M(ma(1,1),:)];
end
for x=1:31
    if F(x,3)>F(x,4)
        F(x,5)=1;
    else
        F(x,5)=2;
    end
end
for x=1:31
    if F(x,5)~=F(x,2)
        F(x,6)=0;
    else
        F(x,6)=1;
    end
end