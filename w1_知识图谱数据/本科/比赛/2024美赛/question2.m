A1=[];
A2=[];
A=table2array(A)
for i=1:31
    C=[];
    for x=1:1188
        if A(x,1)==i
            C=[C;A(x,:)];
        end
    end
    for m=1:size(C,1)
        if C(m,4)==2
            C(m,4)=0;
        end
    end
    C1=C;
    for j=2:size(C,1)
        for k=1:size(C,1)-j
            if C(j,4)==1&&C(j-1,4)==0&&C(j+k,4)==1&&ismember(0,C(j:j+k,4))==0
                C1(j,4)=0;
                C1(j+k,4)=k;
                C1(1,4)=0;
            elseif C(j,4)==1&&C(j-1,4)==0&&C(j+1,4)==0
                C1(j,4)=0;
            end
        end
    end
    A1=[A1;C1];
end
                
for i=1:31
    C=[];
    for x=1:1188
        if A(x,1)==i
            C=[C;A(x,:)];
        end
    end
    for m=1:size(C,1)
        if C(m,4)==1
            C(m,4)=0;
        end
    end
    C2=C;
    for j=2:size(C,1)
        for k=1:size(C,1)-j
            if C(j,4)==2&&C(j-1,4)==0&&C(j+k,4)==2&&ismember(0,C(j:j+k,4))==0
                C2(j,4)=0;
                C2(j+k,4)=k;
                C2(1,4)=0;
            elseif C(j,4)==2&&C(j-1,4)==0&&C(j+1,4)==0
                C2(j,4)=0;
            end
        end
    end
    A2=[A2;C2];
end
