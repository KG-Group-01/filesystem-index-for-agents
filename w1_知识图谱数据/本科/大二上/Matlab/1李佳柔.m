clc,clear
A=xlsread('2019年');
[m,n]=size(A);
B=[];
for j=1:n
    if j==1||j==25||j==26||j==27
        B(:,j)=(max(A(:,j))-A(:,j))/(max(A(:,j))-min(A(:,j)));
    else
        B(:,j)=(A(:,j)-min(A(:,j)))/(max(A(:,j))-min(A(:,j)));
    end
end
C=B./repmat(sum(B),30,1);
for i=1:m
    for j=1:n
        if C(i,j)==0
            C(i,j)=1;
        end
    end
end
k=log(m);
E=-k*sum(C.*log(C));
D=1-E;
w=D/sum(D);
W=repmat(w,30,1);
Score2019=sum(W.*B,2);
xlswrite('C:\Users\oreo\Matlab\homework2.xlsx',Score2019);
