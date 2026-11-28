A=table2array(A);
for i=1:7284
    if A(i,17)>A(i,18)
        A(i,19)=1;
    else
        A(i,19)=2;
    end
end
C=ones(500,31)*20;
for i=1:31
    B=[];
    for x=1:7284
        if A(x,1)==i
            B=[B;A(x,16)];%
        end
    end
    B=[B;ones(500-length(B),1)*20];
    C(:,i)=B;
end
